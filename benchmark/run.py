"""Run a question set through the real assistant (Ollama + MCP + documents), save every answer at once, and score it.

    python -m benchmark.run benchmark/dev_questions_v2.json --model qwen3.5:4b [--smoke] [--only S1,D07]
    python -m benchmark.run benchmark/dev_questions_v2.json --rejudge benchmark/results/<file>.jsonl

- Every answered question is one line of a .jsonl file. A run that stopped continues where it was, but only with the same
  model, settings, questions and agent code (the file name carries a fingerprint of the code).
- The assistant receives the question, the map selection and the conversation only. Expected values are used after the answer.
- Two results are kept apart:
  UNASSISTED  the model alone: right tool and right arguments on its first try, no second request by the agent, and the
              expected facts (and citations) in its own text, before any check;
  ASSISTED    the answer the user sees, after the checks, repairs and added facts of the agent.
- Score (100): tool 20, arguments 20, grounded 20, citations 15, context 10, Arabic 10, stability 5; a dimension is the mean over
  the cases where it applies. Tool and arguments count half for the first try. The Arabic score is only a technical check
  (Arabic script, no leaked codes); people judge the language.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from statistics import mean, median

from assistant import settings, state
from assistant.agent import FACTS_TITLE, QUOTES_TITLE, Agent
from assistant.arabic import digits
from assistant.evidence import split_sentences
from assistant.llm import create
from assistant.mcp_client import McpTools, ToolResult

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = {"tool": 20, "args": 20, "grounded": 20, "citations": 15, "context": 10, "arabic": 10, "stability": 5}
CONTEXT = {"ambiguity", "follow_up", "selection", "clarify_distance", "switch"}
LEAK = re.compile(r"no_modelled|runoff_|rain_mode|place_id|schools_|describe_|\{|[一-鿿Ѐ-ӿ]")


# ------------------------------------------------------------------------------------------------ judging
def _has(text: str, pattern: str) -> bool:
    parts = [p + (r"\d*" if re.search(r"\\\.\d+$", p) else r"(?!\d)") for p in pattern.split("|")]      # 13.1 also accepts 13.102
    return re.search(r"(?<![\d.])(?:" + "|".join(parts) + ")", text) is not None


def _find(x, key):
    """All values of a key anywhere in a nested structure."""
    if isinstance(x, dict):
        for k, v in x.items():
            if k == key:
                yield v
            yield from _find(v, key)
    elif isinstance(x, list):
        for v in x:
            yield from _find(v, key)


def _args_ok(expected: dict, records: list[dict]) -> float:
    """Share of the expected argument values that one call of a right tool used."""
    best = 0.0
    for rec in records:
        ok = 0
        for k, want in expected.items():
            got = [v for v in _find(rec, k) if v is not None]
            ok += (not got) if want is None else any(
                abs(float(g) - want) < 1e-6 if isinstance(want, (int, float)) and isinstance(g, (int, float)) else str(g) == str(want) for g in got)
        best = max(best, ok / len(expected))
    return best


def judge(case: dict, r: dict, tomorrow: str) -> dict:
    """`r`: status, text, trace, grounding, results (as saved in the .jsonl file)."""
    want, g = case["tool"], r.get("grounding") or {}
    fill = lambda ps: [p.replace("{tomorrow}", tomorrow) for p in ps or []]
    facts, answer, banned = fill(case.get("facts")), fill(case.get("answer")), case.get("not") or []
    done = [t for t in r["trace"] if t["status"] != "rejected"]
    relevant = lambda t: t["tool"] != "search_places" or "search_places" in want            # a place look-up first is allowed
    used, tried = [t["tool"] for t in done if relevant(t)], [t for t in r["trace"] if relevant(t)]
    assists = g.get("assists") or []
    out = {}
    if not want:
        out["tool"] = out["tool_first"] = float(not used)
    elif case.get("all_tools"):
        out["tool"] = len(set(want) & set(used)) / len(want)
        out["tool_first"] = len(set(want) & {t["tool"] for t in tried[:len(want)]}) / len(want)
    else:
        out["tool"] = float(any(t in want for t in used))
        out["tool_first"] = float(bool(tried) and tried[0]["tool"] in want)
    if "asked_again_for_a_tool" in assists and want:
        out["tool_first"] = 0.0
    changed = [x for t in r["trace"] for x in t.get("repairs") or [] if "map selection" not in x and "type removed" not in x]
    rejected = sum(t["status"] == "rejected" for t in r["trace"])
    if want and case.get("args") is not None:
        records = [{"a": t["arguments"], "q": [x["query"] for x in r.get("results") or [] if x["tool"] == t["tool"]]} for t in done if t["tool"] in want]
        out["args"] = _args_ok(case["args"], records)
        out["args_first"] = out["args"] if r["trace"] and not changed and not rejected else 0.0
    final = digits(r["text"])
    own = final.split(FACTS_TITLE)[0].split(QUOTES_TITLE)[0]
    raw = digits(g.get("model_text") or "")
    if facts and r["status"] != "clarify":
        out["facts_model"] = sum(_has(own, f) for f in facts) / len(facts)
        out["facts_answer"] = sum(_has(final, f) for f in facts) / len(facts)
    n, bad = len(split_sentences(raw)), len(g.get("removed_sentences") or [])
    if n:
        out["clean"] = max(0.0, 1 - bad / n)
    parts = [out[k] for k in ("facts_model", "clean") if k in out]
    if parts:
        out["grounded"] = sum(parts) / len(parts)
    if case.get("docs"):
        cited = g.get("cited_documents") or []                  # 1 = cited and from an expected document, 0.5 = another document
        out["citations"] = (1.0 if any(str(c).startswith(tuple(case["docs"])) for c in cited) else 0.5) if cited else 0.0
    status = case.get("status", "ok")
    if case["cat"] in CONTEXT:
        out["context"] = float(r["status"] == status) if "status" in case else (out.get("args", 1.0) if r["status"] == "ok" else 0.0)
    letters, arabic = len(re.findall(r"[^\W\d_]", own)), len(re.findall(r"[؀-ۿ]", own))
    out["arabic"] = (1.0 if letters and arabic / letters > 0.6 else 0.5 if arabic else 0.0) * (0.7 if LEAK.search(raw) else 1.0)
    out["stability"] = float(r["status"] != "error" or status == "error")
    wrong, missing = [p for p in banned if re.search(p, final)], [p for p in answer if not re.search(p, final)]
    out["passed"] = (out["tool"] == 1 and out.get("args", 1) == 1 and out.get("facts_answer", 1) == 1 and out.get("citations", 1) > 0
                     and not wrong and not missing and r["status"] == status)
    # the model alone
    text_ok = status == "clarify" or (bool(raw) and all(_has(raw, f) for f in facts) and all(re.search(p, raw) for p in answer)
                                      and not any(re.search(p, raw) for p in banned) and (not case.get("docs") or bool(re.search(r"\[\d{1,2}\]", raw))))
    out["raw_text_ok"] = float(text_ok)
    out["unassisted"] = out["tool_first"] == 1 and out.get("args_first", 1) == 1 and not rejected and not assists and text_ok
    out["unassisted_clean"] = out["unassisted"] and not bad
    out.update(wrong=wrong, missing=missing, removed=bad, sentences=n, rejected=rejected, repairs=changed, assists=assists, fallback=g.get("fallback"))
    return out


def score(rows: list[dict]) -> dict:
    col = lambda k: [r["judge"][k] for r in rows if k in r["judge"]]
    avg = lambda k: mean(col(k)) if col(k) else None
    half = lambda k: None if not col(k) else (avg(k) + avg(k + "_first")) / 2
    dims = {"tool": half("tool"), "args": half("args"), **{k: avg(k) for k in ("grounded", "citations", "context", "arabic", "stability")}}
    known = {k: v for k, v in dims.items() if v is not None}
    r3 = lambda v: None if v is None else round(v, 3)
    return {"dimensions": {k: f"{v * WEIGHTS[k]:.1f}/{WEIGHTS[k]}" for k, v in known.items()},
            "total_100": round(100 * sum(v * WEIGHTS[k] for k, v in known.items()) / sum(WEIGHTS[k] for k in known), 1),
            "first_try": {"tool": r3(avg("tool_first")), "args": r3(avg("args_first"))}, "after_checks": {"tool": r3(avg("tool")), "args": r3(avg("args"))}}


# ------------------------------------------------------------------------------------------------ machine
class Sampler(threading.Thread):
    """GPU memory and load, free RAM and CPU load, every 2 seconds."""

    class _Mem(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "avail", "ct", "ca", "vt", "va", "x")]

    def __init__(self):
        super().__init__(daemon=True)
        self.rows, self.stop, self._cpu = [], threading.Event(), None

    def cpu(self):
        t = [ctypes.c_ulonglong() for _ in range(3)]
        ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in t))
        idle, total = t[0].value, t[1].value + t[2].value
        old, self._cpu = self._cpu, (idle, total)
        return None if not old or total == old[1] else round(100 * (1 - (idle - old[0]) / (total - old[1])))

    def once(self) -> dict:
        row = {}
        try:
            v = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=10).stdout.split(",")
            row = {"vram_mib": int(v[0]), "gpu_pct": int(v[1])}
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
        if sys.platform == "win32":
            m = self._Mem()
            m.n = ctypes.sizeof(m)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            row["ram_free_mib"], row["cpu_pct"] = m.avail >> 20, self.cpu()
        return row

    def run(self):
        while not self.stop.wait(2):
            self.rows.append(self.once())

    def take(self) -> dict:
        rows, self.rows = self.rows, []
        col = lambda k: [r[k] for r in rows if r.get(k) is not None]
        return {k: v for k, v in {"vram_max_mib": max(col("vram_mib"), default=None), "ram_free_min_mib": min(col("ram_free_mib"), default=None),
                                  "gpu_pct_mean": round(mean(col("gpu_pct"))) if col("gpu_pct") else None,
                                  "cpu_pct_mean": round(mean(col("cpu_pct"))) if col("cpu_pct") else None}.items() if v is not None}


def _ollama(host: str, path: str, body=None):
    req = urllib.request.Request(host + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
        return json.load(r)


def loaded(host: str) -> list[dict]:
    """The same facts as `ollama ps`."""
    return [{"model": m["name"], "size_mib": m["size"] >> 20, "vram_mib": m["size_vram"] >> 20, "gpu_share": round(m["size_vram"] / m["size"], 3),
             "context": m.get("context_length"), "digest": m.get("digest", "")[:12]} for m in _ollama(host, "/api/ps")["models"]]


def fingerprint(*patterns: str) -> str:
    h = hashlib.sha256()
    for f in sorted({f for p in patterns for f in ROOT.glob(p)}):
        h.update(f.relative_to(ROOT).as_posix().encode() + f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


AGENT_CODE = ("assistant/*.py", "mcp_server/**/*.py", "mcp_server/*.json", "src/*.py")


class FaultyTools:
    """The real tools, except that one tool reports a failure (questions about an unavailable service)."""

    def __init__(self, tools, fault: dict):
        self.tools, self.fault = tools, fault

    def list_tools(self):
        return self.tools.list_tools()

    def call(self, name, args):
        if name != self.fault["tool"]:
            return self.tools.call(name, args)
        from mcp_server import responses
        if self.fault["code"] == "no_forecast":
            details = {"latest_available": {"forecast_day": "2026-12-12", "freshness_status": "archived"}, "requested_date": None}
            return ToolResult(responses.error(name, "no_forecast", "No forecast for tomorrow has been published.", "لم يُنشر بعد توقع ليوم الغد.", query=args, details=details))
        return ToolResult(responses.error(name, "data_unavailable", "A required local dataset is missing on this machine.",
                                          "مجموعة بيانات محلية مطلوبة غير موجودة على هذا الجهاز.", query=args))


# ------------------------------------------------------------------------------------------------ run
def summarise(head: dict, rows: list[dict]) -> dict:
    secs = sorted(s for r in rows for s in r["seconds"])
    rounds = [x for r in rows for p in r["rounds"] for x in p if x.get("output_s")]
    m = [r["machine"] for r in rows if r.get("machine")]
    n = lambda k: sum(bool(r["judge"][k]) for r in rows)
    total = lambda k: sum(x.get(k) or 0 for x in rounds)
    return {**head, "cases": len(rows), "unassisted": n("unassisted"), "unassisted_clean": n("unassisted_clean"), "assisted_passed": n("passed"),
            "rescued_by_agent": [r["id"] for r in rows if r["judge"]["passed"] and not r["judge"]["unassisted"]],
            "failed": [r["id"] for r in rows if not r["judge"]["passed"]], **score(rows),
            "agent_help": {k: sum(k in r["judge"]["assists"] for r in rows) for k in ("asked_again_for_a_tool", "tool_choice_from_labels", "agent_made_the_call", "asked_for_citations", "empty_reply")},
            "rejected_calls": sum(r["judge"]["rejected"] for r in rows), "cases_with_repaired_arguments": n("repairs"),
            "sentences": sum(r["judge"]["sentences"] for r in rows), "sentences_removed": sum(r["judge"]["removed"] for r in rows),
            "errors": [r["id"] for r in rows if r["status"] == "error"],
            "latency_s": {"mean": round(mean(secs), 1), "median": median(secs), "p90": secs[min(len(secs) - 1, int(0.9 * len(secs)))], "max": secs[-1], "answers": len(secs)},
            "generation_tokens_per_s": round(total("output_tokens") / total("output_s"), 1) if total("output_s") else None,
            "machine": {"vram_max_mib": max((x.get("vram_max_mib", 0) for x in m), default=None), "ram_free_min_mib": min((x.get("ram_free_min_mib", 1 << 30) for x in m), default=None),
                        **{k: round(mean(x[k] for x in m if k in x)) for k in ("gpu_pct_mean", "cpu_pct_mean") if any(k in x for x in m)}}}


def line(row: dict) -> str:
    j = row["judge"]
    return (f"{row['id']:4} final {'PASS' if j['passed'] else 'FAIL'} alone {'PASS' if j['unassisted'] else 'fail'} {row['seconds']} tool {j['tool_first']:.1f}/{j['tool']:.1f} "
            f"args {j.get('args_first', '-')}/{j.get('args', '-')} removed {j['removed']}/{j['sentences']} rejected {j['rejected']} {' '.join(j['assists'])} "
            f"{'wrong ' + str(j['wrong']) if j['wrong'] else ''}{'missing ' + str(j['missing']) if j['missing'] else ''} {row['status']}")


def read_rows(path: Path) -> tuple[dict, list[dict]]:
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    return lines[0], lines[1:]


def finish(path: Path, head: dict, rows: list[dict]) -> None:
    summary = summarise(head, rows)
    path.with_suffix(".summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("questions")
    ap.add_argument("--model")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--rejudge", help="score a saved .jsonl again (after a correction of the questions or of this file); no model is used")
    ap.add_argument("--out", default="benchmark/results")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    raw = Path(a.questions).read_bytes()
    spec = json.loads(raw)
    sha = hashlib.sha256(raw).hexdigest()
    if a.rejudge:
        path = Path(a.rejudge)
        head, rows = read_rows(path)
        by = {c["id"]: c for c in spec["cases"]}
        for r in rows:
            r["judge"] = judge(by[r["id"]], r, r["tomorrow"])
            print(line(r))
        finish(path, {**head, "judged_with_questions_sha256": sha, "judged_with_harness": fingerprint("benchmark/run.py")}, rows)
        return

    cases = [c for c in spec["cases"] if (not a.smoke or c.get("smoke")) and (not a.only or c["id"] in a.only.split(","))]
    cfg = settings.load(**({"model": a.model} if a.model else {}))
    code = fingerprint(*AGENT_CODE)
    path = Path(a.out) / f"{Path(a.questions).stem}__{re.sub(r'[^A-Za-z0-9.]+', '-', cfg.model)}__agent-{code}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    if path.exists():
        head, rows = read_rows(path)
        if head["questions_sha256"] != sha:
            raise SystemExit(f"{path.name} was made with other questions; use --rejudge, or move the file away")
        rows = [r for r in rows if r["id"] in {c["id"] for c in cases}]
        print(f"continuing {path.name}: {len(rows)} of {len(cases)} already answered")
    todo = [c for c in cases if c["id"] not in {r["id"] for r in rows}]
    if todo:
        for m in loaded(cfg.host):                              # one model at a time on a 4 GB card
            if m["model"] != cfg.model and not m["model"].startswith(cfg.model + ":"):
                _ollama(cfg.host, "/api/generate", {"model": m["model"], "keep_alive": 0})
        time.sleep(2)
        tools, model = McpTools(cfg.tool_timeout_s), create(cfg)
        agent = Agent(model, tools, cfg)
        watch = Sampler()
        before = watch.once()
        t0 = time.perf_counter()
        error = None
        try:
            warm = agent.warm_up()
        except Exception as exc:  # noqa: BLE001 (a model that does not start is a result too)
            warm, error = {}, f"{type(exc).__name__}: {exc}"[:300]
        start = {"at": state.local_now().isoformat(timespec="seconds"), "cold_start_s": round(time.perf_counter() - t0, 1), "warm_prompt": warm, "error": error,
                 "loaded": loaded(cfg.host), "num_gpu_used": model.num_gpu, "before_loading": before}
        if not path.exists():
            head = {"questions": spec["name"], "questions_sha256": sha, "model": cfg.model, "model_info": model.describe(), "agent_code": code,
                    "harness": fingerprint("benchmark/run.py"), "settings": {k: getattr(cfg, k) for k in ("num_ctx", "num_predict", "temperature", "think", "num_gpu")}, "start": start}
            path.write_text(json.dumps(head, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(start, ensure_ascii=False), flush=True)
        watch.start()
        for c in todo:
            agent.tools = FaultyTools(tools, c["fault"]) if c.get("fault") else tools
            msgs, ctx, secs, rounds, traces = [], None, [], [], []
            tomorrow = datetime.fromordinal(state.local_now().date().toordinal() + 1).date().isoformat()
            for t in c["turns"]:
                msgs.append({"role": "user", "content": t["q"]})
                r = agent.answer(msgs, t.get("sel"), ctx)
                ctx = r["context"]
                msgs.append({"role": "assistant", "content": r["text"]})
                secs.append(r["technical"]["performance"]["total_s"])
                rounds.append(r["technical"]["performance"].get("rounds") or [])
                traces.append({"status": r["status"], "text": r["text"], "trace": r["trace"]})
            row = {"id": c["id"], "cat": c["cat"], "questions": [t["q"] for t in c["turns"]], "tomorrow": tomorrow, "at": state.local_now().isoformat(timespec="seconds"),
                   "seconds": secs, "rounds": rounds, "machine": watch.take(), "status": r["status"], "text": r["text"], "options": r["options"],
                   "limitations": r["limitations"], "sources": [s["title"] for s in r["sources"]], "trace": r["trace"], "results": r["technical"].get("results"),
                   "grounding": r["technical"].get("grounding"), "documents": r["technical"].get("documents"), "error": r["technical"].get("error"),
                   "earlier_turns": traces[:-1]}
            row["judge"] = judge(c, row, tomorrow)
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows.append(row)
            print(line(row), flush=True)
        watch.stop.set()
        tools.close()
        print("loaded at the end:", json.dumps(loaded(cfg.host)), flush=True)
    finish(path, head, rows)


if __name__ == "__main__":
    main()
