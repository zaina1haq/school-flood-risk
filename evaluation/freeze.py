"""Freeze of the core system for the final evaluation: record it, check it, fix the forecast, start the interface.

    .venv\\Scripts\\python evaluation\\freeze.py record      write evaluation/freeze_record.json (once)
    .venv\\Scripts\\python evaluation\\freeze.py check       compare this computer with the record (changes nothing)
    .venv\\Scripts\\python evaluation\\freeze.py reference   fix the forecast of the evaluation (needs the refresh task off)
    .venv\\Scripts\\python evaluation\\freeze.py interface   check, then start Streamlit with the frozen settings

This folder is outside the frozen core and never opens a question file. Explanation: docs/FREEZE_2026-12-18.md
"""
from __future__ import annotations

import hashlib
import importlib.metadata as md
import json
import os
import platform
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
RECORD, REFERENCE = ROOT / "evaluation" / "freeze_record.json", ROOT / "evaluation" / "forecast_reference.json"
COMMIT = "1e4c0be5a3b9377a421705a931dc1b46d16ba2a6"
CORE = ["app", "assistant", "mcp_server", "src", "db", "catalogue", "scripts", "benchmark/run.py", "requirements.txt"]
TASK = r"\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh"
# Every setting is written out, so that nothing depends on a default or on the terminal that starts the interface.
ENV = {"SFR_VECTOR_BACKEND": "postgis", "SFR_VECTOR_FALLBACK": "none", "SFR_PCBS_BACKEND": "postgres", "SFR_PCBS_FALLBACK": "none",
       "SFR_RAG_BACKEND": "pgvector", "SFR_RAG_FALLBACK": "none", "PGHOST": "localhost", "PGPORT": "5432",
       "PGDATABASE": "school_flood_risk", "PGUSER": "sfr_reader", "SFR_LLM_PROVIDER": "ollama", "SFR_LLM_MODEL": "qwen3.5:4b",
       "SFR_LLM_HOST": "http://127.0.0.1:11434", "SFR_LLM_NUM_CTX": "12288", "SFR_LLM_NUM_PREDICT": "500", "SFR_LLM_TEMPERATURE": "0",
       "SFR_LLM_THINK": "false", "SFR_LLM_KEEP_ALIVE": "30m", "SFR_LLM_NUM_GPU": "99", "SFR_LLM_TIMEOUT_S": "300"}
# Files the tools read. Forecast files are not here: they belong to the forecast reference.
DATA = {"rasters and boundaries (data/raw)": ["data/raw/wb_FHI/*", "data/raw/boundaries/*"],
        "derived layers": ["data/processed/fhi/*", "data/processed/nablus_governorate.gpkg", "data/processed/schools_primary_moe2015.gpkg",
                           "data/processed/schools_fhi_nablus.gpkg"],
        "gazetteer": ["data/processed/gazetteer/*"], "PCBS files": ["data/processed/pcbs/*"], "map images": ["data/processed/ui/*"],
        "document index": ["rag/index/*"], "document corpus": ["rag/corpus/*"]}


def sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(pairs) -> str:
    return hashlib.sha256("\n".join(f"{a} {b}" for a, b in sorted(pairs)).encode()).hexdigest()


def git(*a: str) -> str:
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True).stdout.strip()


def code() -> dict:
    from benchmark.run import AGENT_CODE, fingerprint
    return {"commit": COMMIT, "core_paths": CORE, "core_equals_commit": not git("diff", "--name-only", COMMIT, "--", *CORE),
            "untracked_in_core": git("ls-files", "--others", "--exclude-standard", "--", *CORE).splitlines(),
            "agent_code": fingerprint(*AGENT_CODE), "interface_code": fingerprint("app/*.py"), "harness": fingerprint("benchmark/run.py")}


def runtime() -> dict:
    pk = {d.metadata["Name"].lower().replace("_", "-"): d.version for d in md.distributions()}
    return {"python": platform.python_version(), "packages": len(pk), "packages_sha256": digest(pk.items()),
            "main_packages": {k: pk.get(k) for k in ("streamlit", "folium", "streamlit-folium", "mcp", "psycopg", "rasterio", "geopandas", "numpy", "fastembed", "onnxruntime")}}


def files() -> dict:
    out = {}
    for group, patterns in DATA.items():
        fs = sorted({f for p in patterns for f in ROOT.glob(p) if f.is_file() and f.name != ".gitkeep"})
        out[group] = {"files": len(fs), "sha256": digest((f.relative_to(ROOT).as_posix(), sha(f)) for f in fs)}
    return out


def models() -> dict:
    from src.model_cache import resolve_cache_dir
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    get = lambda p: json.load(op.open(ENV["SFR_LLM_HOST"] + p, timeout=20))
    llm = next((m for m in get("/api/tags")["models"] if m["name"] == ENV["SFR_LLM_MODEL"]), {})
    cache = resolve_cache_dir()[0]
    emb = sorted(f for f in cache.glob("models--*MiniLM*/snapshots/*/*") if f.is_file())
    return {"llm": ENV["SFR_LLM_MODEL"], "llm_digest": llm.get("digest"), "quantization": llm.get("details", {}).get("quantization_level"),
            "ollama": get("/api/version")["version"], "embedding_files": {f.name: sha(f) for f in emb}}


def database() -> dict:
    import psycopg
    with psycopg.connect(host=ENV["PGHOST"], port=ENV["PGPORT"], dbname=ENV["PGDATABASE"], user=ENV["PGUSER"], connect_timeout=5,
                         options="-c default_transaction_read_only=on") as c:
        q = lambda s: c.execute(s).fetchall()
        tables = ["sfr." + t for t in ("governorate", "locality", "school", "place", "indicator", "indicator_level", "indicator_value")] + \
                 ["rag." + t for t in ("index_build", "document", "passage", "passage_window")]
        content = {}
        for t in tables:             # row order does not matter; every column is included
            n, h = q(f"SELECT count(*), md5(coalesce(string_agg(h, '' ORDER BY h), '')) FROM (SELECT md5(x::text) h FROM {t} x) y")[0]
            content[t] = {"rows": n, "md5": h}
        return {"postgresql": q("SHOW server_version")[0][0], "extensions": dict(q("SELECT extname, extversion FROM pg_extension ORDER BY 1")),
                "role": ENV["PGUSER"], "role_can_write": q("SELECT has_table_privilege('sfr.school', 'INSERT, UPDATE, DELETE')")[0][0],
                "imported_files": {k: s.strip() for k, s in q("SELECT file_key, sha256 FROM sfr.import_file ORDER BY 1")}, "tables": content}


def snapshot() -> dict:
    return {"code": code(), "settings": ENV, "runtime": runtime(), "models": models(), "data": files(), "database": database()}


def task_state() -> str:
    r = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-ScheduledTask -TaskPath '{TASK.rsplit(chr(92), 1)[0]}\\' -TaskName '{TASK.rsplit(chr(92), 1)[1]}').State"],
                       capture_output=True, text=True)
    return r.stdout.strip() or "not found"


def forecast() -> dict:
    """What the system itself would use now for 'tomorrow', with the checksums of that bundle."""
    from mcp_server import data
    from src import config
    s = data.select_forecast()
    if not s["ok"]:
        return {"run_id": None, "problem": s["code"]}
    run = s["run"]
    manifest = Path(run.rain_path).with_suffix(".bundle.json")
    return {"run_id": run.run_id, "forecast_day": run.window_local_date, "today_local": s["freshness"]["today_local"], "model_run_utc": run.init_utc,
            "bundle_manifest": manifest.name, "bundle_manifest_sha256": sha(manifest), "rain_sha256": sha(Path(run.rain_path)), "runoff_sha256": sha(Path(run.runoff_path)),
            "pointer_sha256": sha(config.FORECAST_POINTER), "refresh_status_sha256": sha(config.FORECAST_POINTER.with_name(config.FORECAST_STATUS_NAME)),
            "valid_runs": digest((r.run_id, r.window_local_date) for r, _ in data.available_runs()["runs"])}


def live(env: dict) -> list[tuple[str, bool, str]]:
    """Real MCP server in the frozen settings: each store answers itself; with an unreachable database no file answers instead."""
    from assistant.mcp_client import McpTools
    calls = [("PostGIS", "schools_near", {"location": {"lat": 32.14, "lon": 35.29}, "radius_m": 1000, "rain_mode": "none"}, "school_selection", "postgis"),
             ("PCBS", "pcbs_indicator", {"indicator": "schools_all_authorities", "geography": "1115"}, "statistics_store", "postgres"),
             ("pgvector", "search_documents", {"query": "How is runoff calculated with the SCS-CN method?", "k": 3}, "store", "pgvector")]

    def find(x, key):
        if isinstance(x, dict):
            return x[key] if key in x else next((v for v in (find(y, key) for y in x.values()) if v), None)
        return next((v for v in (find(y, key) for y in x) if v), None) if isinstance(x, list) else None
    out, old = [], dict(os.environ)
    for label, extra in (("", {}), (" without database", {"PGPORT": "1"})):
        os.environ.update({**env, **extra})
        tools = McpTools()
        try:
            for name, tool, args, key, want in calls:
                r = tools.call(tool, args)
                st = find(r.payload or {}, key) or {}
                code_ = find(r.payload or {}, "code")
                ok = r.ok and st.get("used") == want and not st.get("fallback_reason") if not extra else not r.ok and code_ == "data_unavailable" and st.get("used") != "files"
                out.append((name + label, bool(ok), f"used={st.get('used')}" if not extra else f"refused: {code_}"))
        finally:
            tools.close()
            os.environ.clear()
            os.environ.update(old)
    return out


def compare(want, got, at="") -> list[str]:
    if isinstance(want, dict) and isinstance(got, dict):
        return [d for k in sorted(want.keys() | got.keys()) for d in compare(want.get(k), got.get(k), f"{at}/{k}")]
    return [] if want == got else [f"{at}: frozen {want!r}, now {got!r}"]


def check(need_reference: bool = False) -> bool:
    rec = json.loads(RECORD.read_text(encoding="utf-8"))
    diffs = compare(rec["frozen"], snapshot())
    print("core, settings, models, data, database:", "equal to the record" if not diffs else "DIFFERENT")
    for d in diffs:
        print("  ", d)
    good = not diffs
    for name, ok, note in live(ENV):
        print(f"{name}: {'ok' if ok else 'FAILED'} ({note})")
        good &= ok
    now = forecast()
    if REFERENCE.exists():
        ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
        d, task = compare(ref["forecast"], now), task_state()
        print("forecast reference:", "unchanged" if not d else "CHANGED", f"({now.get('run_id')}); refresh task: {task}")
        for x in d:
            print("  ", x)
        good &= not d and task == "Disabled"
    else:
        print(f"forecast reference: not fixed yet; now the system uses {now.get('run_id')} for {now.get('forecast_day')}")
        good &= not need_reference
    print("RESULT:", "READY" if good and REFERENCE.exists() else "frozen state confirmed" if good else "NOT READY")
    return good


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if what == "record":
        if RECORD.exists():
            raise SystemExit("freeze_record.json exists already; a frozen record is not overwritten")
        s = snapshot()
        if not s["code"]["core_equals_commit"] or s["code"]["untracked_in_core"] or s["database"]["role_can_write"]:
            raise SystemExit(f"not recorded: {s['code']}")
        RECORD.write_text(json.dumps({"recorded_utc": stamp, "frozen": s}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("written:", RECORD.name)
        return 0
    if what == "check":
        return 0 if check() else 1
    if what == "reference":
        if REFERENCE.exists():
            raise SystemExit("forecast_reference.json exists already; move it away only if the whole evaluation starts again")
        if task_state() != "Disabled":
            raise SystemExit("the hourly refresh is still on; disable the task first, or the forecast can change")
        f = forecast()
        if not f["run_id"]:
            raise SystemExit("no valid forecast for tomorrow; run scripts\\refresh_forecast.py once, then try again")
        REFERENCE.write_text(json.dumps({"fixed_utc": stamp, "forecast": f}, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("fixed:", f["run_id"], "for", f["forecast_day"], "- valid until midnight, Asia/Hebron")
        return 0
    if what == "interface":
        if not check(need_reference=True):
            return 1
        return subprocess.call([sys.executable, "-m", "streamlit", "run", "app/streamlit_app.py", "--server.address", "127.0.0.1", "--server.port", "8511"],
                               cwd=ROOT, env={**os.environ, **ENV})
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
