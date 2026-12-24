"""The agent: one loop between the language model and the read-only MCP tools, and the interface answer.

    answer(messages, selection=None, context=None) -> dict          (contract: docs/AGENT_ARCHITECTURE.md)

The model chooses the tools and writes the Arabic sentences. Code decides everything that must be exact: which calls
are allowed (guard), which sentences are supported (evidence), and the table, map, sources and limits (compose).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import timedelta

from assistant import arabic, compose, documents, prompt, safeguard, settings, state, verify
from assistant.evidence import NO_FORECAST_CLAIM, Evidence, asks_outcome, check_text, collect, counts_asked, drop_verdict, fix_school_names, fix_wording, recite, split_sentences, tidy
from assistant.safeguard import FHI_MEANING, FHI_MEANING_EN, FLOOD_UNKNOWN, NOT_A_PROMISE, RUNOFF_EQUATION, RUNOFF_MEANING
from assistant.guard import FOLLOW_UP, QUESTION_WORDS, RAIN_WORDS, Decision, Guard, Turn, model_schema, whole_name
from assistant.llm import ChatModel, ModelError, ModelTimeout, ModelUnavailable, ToolCall, create
from assistant.mcp_client import McpTools, McpUnavailable, ToolResult

log = logging.getLogger("assistant")
ASK = {"ambiguous_place", "needs_radius"}                       # errors only the user can solve
HISTORY = 3                                                     # earlier exchanges shown to the model
SCENARIO_LINE = f"**{compose.SCENARIO_LABEL}**"
SOURCES_TITLE = "**مصادر بيانات المشروع (كما هي في دليل الطبقات):**"
FACTS_TITLE, QUOTES_TITLE = "**من نتائج الأدوات:**", "**نص المصدر:**"
NO_RESULT = "لم أتمكن من الحصول على نتيجة موثّقة لهذا السؤال، لذلك لا أقدّم إجابة بدون مصدر. جرّب صياغة أخرى أو حدّد المكان أو المدرسة."
OUTSIDE = "أستطيع المساعدة فقط في «سيل»، فحص المدارس لخطر الفيضان في محافظة نابلس: المدارس والأماكن، القابلية للفيضان، المطر والجريان، إحصاءات المدارس، ووثائق المشروع."
SMALL_TALK = (r"^\s*(?:مرحبا|اهلا|السلام عليكم|صباح|مساء|شكرا|يعطيك العافيه|hello|hi|thanks)",
              r"(?:مين انت|من انت|شو بتعمل|ماذا تستطيع|كيف تساعد|شو بتقدر)")
# The project's own sentence replaces a removed claim about safety or water depth, so that the question is still answered.
NOT_THE_ANSWER = {                                                      # true sentences from the documents that are not (all of) what was asked
    "no": "لم أجد في الوثائق إجابة مباشرة عن هذا السؤال. ما يلي مذكور فيها عن موضوع قريب، ولا يكفي كإجابة:",
    "partly": "وجدت في الوثائق إجابة عن جزء من السؤال فقط:",
    "unknown": "لم أتمكن من التأكد من أن ما يلي يجيب عن سؤالك، لكنه مذكور في الوثائق:"}
NOT_A_DEPTH = "الجريان المحسوب ليس ارتفاع المياه أو عمقها عند المدرسة: هو الجزء من مطر كل خلية (بالملم) الذي يسيل على السطح بعد الفواقد، ولا يُحسب إلى أين تنتقل."
DEPTH_WORDS = (r"ارتفاع\s+(?:ال)?(?:مي|ميه|ماء|مياه|فيضان)", r"عمق\s+(?:ال)?(?:مي|ميه|ماء|مياه|فيضان|غمر)", r"منسوب", r"water (?:level|depth)", r"flood depth")
PROJECT_WORDS = (r"مدرس", r"مدارس", r"مطر", r"امطار", r"شتت?", r"نزل", r"هطل", r"ملم", r"جريان", r"فيضان", r"قابلي", r"سكان", r"احصا", r"سيول", r"غرق")
AREA_WORDS = (r"مساح", r"منطق", r"محيط", r"حول", r"حوال", r"ضمن", r"نطاق", r"قريب", r"area", r"around", r"within")
STATIC_WORDS = (r"قابلي", r"مؤشر", r"fhi", r"susceptib", r"(?<!\w)وين(?!\w)", r"(?<!\w)اين(?!\w)")
SAFETY_WORDS = (r"(?<!\w)(?:ال)?(?:امن|امنه|امان|بامان|سليمه)(?!\w)", r"(?<!\w)(?:ال)?خطر(?!\s+الفيضان)", r"(?<!\w)safe")
RANK_WORDS = (r"رتب", r"ترتيب", r"(?<!\w)(?:ال)?(?:اعلي|اعلى|اكثر|اكبر)(?!\w)", r"(?<!\w)(?:rank|sort|highest|most)(?!\w)")
RAIN_ARGS = ("rain_mode", "scenario_mm", "forecast_date", "run_id")
RAIN_FREE = ("schools_near", "school_profile", "schools_in_area", "aggregate")      # tools with rain_mode "none"
FORECAST_LIMITS = ("rain_9km", "no_intensity", "single_run", "archived_forecast")
EXACT = ("no_forecast", "no_results", "unknown_place", "outside_coverage")   # shown in the project's own words


def _error_text(payload: dict) -> str:
    e = payload.get("error") or {}
    d = e.get("details") or {}
    if e.get("code") == "no_forecast":
        last = d.get("latest_available") or {}
        if d.get("requested_run_id"):
            return "لا يوجد تشغيل للتوقع بهذا المعرّف."
        day = d.get("requested_date")
        text = f"لا يوجد توقع محفوظ ليوم {day}." if day else "لم يُنشر بعد توقع ليوم الغد."
        if last.get("forecast_day"):
            text += f" أحدث توقع متوفر هو ليوم {last['forecast_day']}" + (
                {"tomorrow": " (الغد).", "today": " (اليوم، وليس الغد).", "later": " (بعد الغد)."}.get(last.get("freshness_status"), " (مؤرشف، وليس توقع الغد)."))
        return text + " غياب التوقع لا يعني عدم وجود جريان."
    if payload.get("tool") == "search_documents":
        if e.get("code") == "no_results":
            return "لا تغطي وثائق المشروع المفهرسة هذا السؤال بشكل كافٍ، لذلك لا أقدّم إجابة بدون مصدر."
        if e.get("code") == "data_unavailable":
            return "البحث في الوثائق غير متوفر الآن (مشكلة تقنية)، وهذا لا يعني أن الموضوع غير مغطى."
    return e.get("message_ar") or "تعذّر تنفيذ الطلب."


def _no_rain_note(payload: dict) -> str:
    """One short line for a question that did not ask about rain: why the answer has no runoff column."""
    day = ((payload.get("error") or {}).get("details") or {}).get("requested_date")
    return "هذه النتيجة لا تشمل المطر والجريان، لأن توقع " + (f"يوم {day}" if day else "يوم الغد") + " غير متوفر."


class Agent:
    def __init__(self, model: ChatModel, tools, cfg: settings.Settings | None = None, now=state.local_now):
        self.model, self.tools, self.cfg, self.now = model, tools, cfg or settings.Settings(), now
        self.guard = self.schemas = None

    def prepare(self) -> None:
        if self.guard is None:
            listed = [t for t in self.tools.list_tools() if getattr(t.annotations, "read_only_hint", False)]
            self.guard, self.schemas = Guard(listed), [model_schema(t) for t in listed]

    def warm_up(self) -> dict:
        """Load the model and let it read the instructions and tools once, so that the first question is not slow."""
        self.prepare()
        return self.model.chat([{"role": "system", "content": prompt.SYSTEM}, {"role": "user", "content": "مرحبا"}],
                               self.schemas).stats

    def answer(self, messages: list[dict], selection: dict | None = None, context: dict | None = None) -> dict:
        t0 = time.perf_counter()
        run = _Run(self, messages, selection, context)
        try:
            self.prepare()
            out = run.go()
        except McpUnavailable as exc:
            log.warning("mcp: %s", exc)
            out = run.failure("أدوات البيانات غير متوفرة الآن على هذا الجهاز. هذه مشكلة تقنية ولا تعني عدم وجود خطر.", str(exc))
        except ModelUnavailable as exc:
            log.warning("model: %s", exc)
            out = run.failure("النموذج اللغوي المحلي (Ollama) غير متوفر الآن. تأكد من تشغيل Ollama ومن تنزيل النموذج.", str(exc))
        except ModelTimeout as exc:
            out = run.failure("استغرق النموذج اللغوي وقتًا أطول من المسموح. حاول مرة أخرى أو اختصر السؤال.", str(exc))
        except ModelError as exc:
            log.warning("model: %s", exc)
            out = run.failure("حدث خطأ في النموذج اللغوي المحلي. حاول مرة أخرى.", str(exc))
        except Exception as exc:  # noqa: BLE001 (the interface always gets an answer; the details go to the log)
            log.exception("unexpected failure")
            run.payloads = []                                       # they may be the cause
            out = run.failure("حدث خطأ غير متوقع في المساعد. هذه مشكلة تقنية ولا تعني عدم وجود خطر.", type(exc).__name__)
        out["technical"].setdefault("performance", {})["total_s"] = round(time.perf_counter() - t0, 1)
        return out


class _Run:
    """One question."""

    def __init__(self, agent: Agent, messages, selection, context):
        self.a, self.cfg = agent, agent.cfg
        self.now = agent.now()
        self.messages = [m for m in messages or [] if isinstance(m, dict) and m.get("content")]
        self.ctx = state.load_context(context, self.now.date())
        self.selection = (selection if isinstance(selection, dict) and selection.get("type") in ("point", "polygon", "school")
                          else None)
        if self.selection:
            self.ctx["selection"] = self.selection
            if self.selection.get("school_id"):
                state.remember_places(self.ctx, [(self.selection["school_id"], self.selection["school_id"])])
        self.question = next((str(m["content"]) for m in reversed(self.messages) if m.get("role") == "user"), "").strip()
        self.trace, self.payloads, self.errors = [], [], []
        self.evidence, self.passages, self.queries, self.fusion = Evidence(), [], [], None
        self.calls = self.rejections = self.protocol_failures = 0
        self.rounds: list = []
        self.done: set = set()
        self.places_done: set = set()                                    # successful calls without their rain arguments
        self.corrected = False
        self.hinted = False
        self.statistic: dict | None = None                               # a PCBS question rejected only for its place name
        self.raw_text, self.first_text, self.assists = "", None, []      # assists: every help of the agent beyond one plain loop

    # ------------------------------------------------------------------------------------------ interface pieces
    def result(self, status, text, options=(), **extra) -> dict:
        rain = compose.forecast_facts(self.payloads)
        if rain["scenario"]:
            text = f"{SCENARIO_LINE}\n\n{text}"                     # written by code in every scenario answer, not left to the model
        limits, keys = compose.limitations(self.payloads, text)
        tables = [t for t in (compose.table(p) for p in self.payloads) if t]
        shown = [p for p in self.payloads if p.get("tool") != "search_places"] or self.payloads
        maps = [x for i, p in enumerate(shown) for x in compose.layers(p, i)]
        used = {n: p for n, p in self.evidence.passages.items() if f"[{n}]" in text}
        tech = {"crs": {"analysis": "EPSG:28191", "map": "EPSG:4326"},
                "distance_method": "straight line in EPSG:28191 (metres)", **rain, "limitation_keys": keys,
                "warnings": sorted({w for p in self.payloads for w in p.get("warnings") or []}),
                "other_tables": tables[:-1],
                "results": [{"tool": p.get("tool"), "query": _short(p.get("query")), "technical": _short(p.get("technical"))}
                            for p in self.payloads],
                "errors": self.errors, "documents": self.fusion,
                "performance": {"rounds": self.rounds, "rejected_calls": self.rejections, "tool_calls": self.calls}, **extra}
        if status != "clarify":
            self.ctx["pending"] = None
        elif (asked := safeguard.topics(self.question)) and not any(x in text for x in safeguard.LEADS.values()):
            text = f"{safeguard.LEADS[asked[0]]}\n\n{text}"          # the limitation does not wait for the choice of a place
        return {"status": status, "text": text, "options": list(options)[:4], "layers": maps,
                "table": tables[-1] if tables else None, "sources": compose.sources(self.payloads, used),
                "limitations": limits, "technical": _json_safe(tech), "trace": self.trace, "context": _json_safe(self.ctx)}

    def failure(self, text, detail) -> dict:
        lines = [x for p in self.payloads for x in compose.headline(p)]          # results already obtained are kept
        if lines:
            text += "\n\nالنتائج التي وصلت من الأدوات قبل ذلك:\n\n" + _lines(lines)
        return self.result("error", text, error=_private(detail))

    # ------------------------------------------------------------------------------------------ loop
    def go(self) -> dict:
        if not self.question:
            return self.result("clarify", "ما سؤالك عن المدارس أو الأماكن في محافظة نابلس؟")
        first = self._resume()                                      # the user answered our own question
        asked = [n for n in arabic.positions(self.question) if n > 0]
        listed = (self.ctx.get("listed") or {}).get("n")
        if not first and listed and asked and max(asked) > listed and len(self.question.split()) <= 8:
            return self.result("clarify", f"القائمة السابقة فيها {listed} فقط. أي واحدة تقصد؟", [x[1] for n in range(1, min(listed, 4) + 1) if (x := state.listed_item(self.ctx, n))])
        if not first and self._nothing_meant():
            return self._ask_subject()
        self.values = arabic.read(self.question, self.now.date())
        self.turn = Turn(self.question, self.values, self.ctx, self.selection, self.now.date())
        for m in self._history():
            if m["role"] == "user":
                self.turn.earlier_distances |= arabic.read(m["content"], self.now.date()).distances_m
        self.evidence.words = arabic.plain(" ".join(m["content"] for m in self._history() if m["role"] == "user") + " " + self.question)
        block = state.state_block(self.ctx, self.selection or self.ctx["selection"], self.now)
        chat = [{"role": "system", "content": prompt.SYSTEM}, *self._history(),
                {"role": "user", "content": prompt.user_message(block, self.question)}]
        if first:
            chat.append({"role": "assistant", "content": "", "tool_calls": [first]})
            out = self._execute([first], chat)
            if out:
                return out
        meaning = None if first else self._fhi_explained(chat) or self._runoff_explained(chat) or self._forecast_explained(chat)
        if meaning:
            return meaning
        nudged = cited = emptied = False
        self.route = None
        for _ in range(self.cfg.max_rounds):
            reply = self.a.model.chat(chat, self.a.schemas)
            self.rounds.append({**reply.stats, "calls": [c.name for c in reply.tool_calls]})
            if reply.tool_calls and self.calls < self.cfg.max_tool_calls:
                calls = reply.tool_calls[:4]
                chat.append({"role": "assistant", "content": reply.text, "tool_calls": calls})
                out = self._execute(calls, chat)
                if out:
                    return out
                if self.rejections >= self.cfg.max_rejections and not self.payloads:
                    break
                continue
            text = self.raw_text = reply.text
            self.first_text = text if self.first_text is None else self.first_text
            if not text and not emptied:
                emptied = True
                self.assists.append("empty_reply")
                chat.append({"role": "user", "content": prompt.EMPTY})
                continue
            if (not self.payloads and not self.errors and "agent_made_the_call" not in self.assists and _only_asks(text)
                    and documents.asks_meaning(self.question) and documents.question_terms(self.question)):
                self.assists.append("agent_made_the_call")              # "what does exposure mean" is never answered or asked back without the documents
                call = ToolCall("search_documents", {"query": self.question[:500]})
                chat += [{"role": "assistant", "content": "", "tool_calls": [call]}]
                self._execute([call], chat)
                self.trace[-1]["repairs"] = ["a question about the meaning of a term: the agent searched the documents"]
                continue
            if not self.payloads and not self.errors and not _only_asks(text) and not arabic.mentions(self.question, *SMALL_TALK):
                if not nudged and (call := self._same_with_other_rain()):
                    nudged = True
                    self.assists.append("agent_made_the_call")
                    chat.append({"role": "assistant", "content": "", "tool_calls": [call]})
                    out = self._execute([call], chat)
                    if self.trace:
                        self.trace[-1]["repairs"] = ["the question only changes the rain or the day: the agent repeated the previous call with it"]
                    if out:
                        return out
                    continue
                if not nudged:
                    nudged = True
                    self.assists.append("asked_again_for_a_tool")
                    chat += [{"role": "assistant", "content": text}, {"role": "user", "content": prompt.NUDGE + self._places_named()}]
                    continue
                if self.route is None:                              # answered twice without a tool: ask only for the choice
                    self.assists.append("tool_choice_from_labels")
                    self.route = self._route()
                    if self.route == "outside_project" and self._asks_term():      # the index decides whether a term belongs to the project
                        self.assists.append("searched_before_refusing")
                        self.route = "search_documents"
                        call = ToolCall("search_documents", {"query": self.question[:500]})
                        chat.append({"role": "assistant", "content": "", "tool_calls": [call]})
                        self._execute([call], chat)
                        self.trace[-1]["repairs"] = ["a question about the meaning of a term: searched before it is called outside the project"]
                        continue
                    if self.route in self.a.guard.schemas:
                        chat[-1] = {"role": "user", "content": prompt.CALL_NOW.format(tool=self.route)}
                        continue
                elif self.route == "search_documents":              # still no call: the search needs only the question itself
                    self.assists.append("agent_made_the_call")
                    call = ToolCall("search_documents", {"query": self.question[:500]})
                    chat.append({"role": "assistant", "content": "", "tool_calls": [call]})
                    self._execute([call], chat)
                    self.trace[-1]["repairs"] = ["the model chose this tool but did not call it; the agent made the call"]
                    continue
            if safeguard.asks_sources(self.question) and not any(p.get("tool") in ("list_layers", "describe_layer") for p in self.payloads) and "listed_sources" not in self.assists:
                self.assists.append("listed_sources")
                call = ToolCall("list_layers", {})
                chat.append({"role": "assistant", "content": "", "tool_calls": [call]})
                self._execute([call], chat)
                self.trace[-1]["repairs"] = ["a question about the data sources: the agent read the catalogue"]
                continue
            if self.passages and not cited and not re.search(r"\[\d{1,2}\]", text) and not any(verify.nothing_found(s) for s in split_sentences(text)):
                cited = True
                self.assists.append("asked_for_citations")
                chat += [{"role": "assistant", "content": text}, {"role": "user", "content": prompt.CITE}]
                continue
            if self.passages and not self.corrected and (note := self._must_correct(text)):
                self.corrected = True
                self.assists.append("asked_to_correct")
                chat += [{"role": "assistant", "content": text}, {"role": "user", "content": note}]
                continue
            return self._finish(text)
        return self._finish("")

    def _asks_term(self) -> bool:
        """"What does X mean", "what is X in a plan": a term of unknown meaning is looked up, not judged by the model."""
        return documents.asks_meaning(self.question) or safeguard.asks_meaning(self.question)

    def _clean(self, text: str) -> tuple[str, list, list]:
        """(text that passed every check, removed sentences, document checks)."""
        v = self.values
        if any(p.get("tool") != "search_documents" for p in self.payloads) and (
                asks_outcome(self.question) or arabic.mentions(self.question, *SAFETY_WORDS)):
            text, verdict = drop_verdict(text)                      # no result says "yes" or "no" to a flood or to safety
            if verdict and "verdict_removed" not in self.assists:
                self.assists.append("verdict_removed")
        text = recite(fix_wording(fix_school_names(text, self.evidence), self.evidence), self.evidence)
        kept, removed = check_text(text, self.evidence, {float(x) for x in v.rain_mm | v.distances_m | v.bare})
        claims: list = []
        if self.passages and kept:
            t0 = time.perf_counter()
            kept, claims, wrong = verify.check_claims(self.a.model, kept, self.evidence.passages, self.queries,
                                                        all(p.get("tool") == "search_documents" for p in self.payloads))
            removed += wrong
            self.rounds.append({"claim_check": len(claims), "seconds": round(time.perf_counter() - t0, 2)})
        return kept, removed, claims

    def _must_correct(self, text: str) -> str | None:
        """One more try for a document answer that contradicts its sources, has nothing left, or overlooked the subject in the passages."""
        kept, removed, claims = self.checked = self._clean(text)
        self.checked_text = text
        if any(c.get("error") for c in claims):
            return None                                             # the check itself failed: another answer could not be checked either
        bad = [r for r in removed if r["problems"][0].startswith("document check")]
        lines = [f"- {r['sentence'][:200]} ({r['problems'][0].split(': ')[-1]}" + (f"; the passage says: \"{r['source_says'][:250]}\"" if r.get("source_says") else "") + ")"
                 for r in removed[:4]]
        terms = documents.question_terms(self.question)
        there = [(en, n) for rx, en in terms for n, p in self.evidence.passages.items() if re.search(rx, re.sub(r"\s+", " ", p.get("passage") or "").lower())]
        missing = any(verify.nothing_found(s) for s in split_sentences(kept))
        hit = None
        if missing:
            t0 = time.perf_counter()
            hit = verify.answering_passage(self.a.model, self.question, self.evidence.passages, self.queries)
            self.rounds.append({"covered_check": bool(hit), "seconds": round(time.perf_counter() - t0, 2)})
            if hit:
                lines.append(f"- You say the documents do not cover it. Passage [{hit[0]}] says: \"{hit[1][:400]}\" If this answers the question, even partly, answer with it.")
        if missing and (there and not re.search(r"\[\d", kept) or hit):
            if there:
                lines.append("- You say the documents do not cover it, but these passages speak about it: " + ", ".join(sorted({f"{en} in [{n}]" for en, n in there})[:5]))
        elif not ((kept and not re.search(r"\[\d", kept) and not missing and not self.evidence.facts) or not kept or any("contradicted" in p or "judges" in p for r in bad for p in r["problems"])):
            return None
        return prompt.CORRECT.format(problems="\n".join(lines)) if lines else None

    def _which_place(self) -> dict | None:
        """The only result is a list of places with the same name: ask with buttons, keep the question for the answer."""
        if not self.turn.unconfirmed or any(p.get("tool") != "search_places" for p in self.payloads):
            return None
        e = {"code": "ambiguous_place", "candidates": self.turn.unconfirmed, "message_ar": self.payloads[-1]["simple"]["message_ar"]}
        out = self._ask("tool", ToolCall("search_places", {}), Decision("call"), {"error": e})
        out["context"]["pending"]["tool"] = None
        return out

    def _route(self) -> str:
        """The model's choice of one tool (or none) as a fixed label, when it did not make a tool call by itself."""
        names = list(self.a.guard.schemas)
        tools = "\n".join(f"- {t['function']['name']}: {t['function']['description'].split('. ')[0]}" for t in self.a.schemas)
        earlier = "; ".join(m["content"][:200] for m in self._history() if m["role"] == "user")
        schema = {"type": "object", "required": ["label"], "properties": {
            "label": {"type": "string", "enum": [*names, "ask_user", "greeting", "outside_project"]}}}
        t0 = time.perf_counter()
        try:
            label = json.loads(self.a.model.structured([
                {"role": "system", "content": prompt.ROUTE + tools},
                {"role": "user", "content": (f"Earlier messages: {earlier}\n" if earlier else "") + f"Message: {self.question}"}], schema))["label"]
        except (ModelError, ValueError, KeyError, TypeError, AttributeError):
            label = "unknown"
        self.rounds.append({"route": label, "seconds": round(time.perf_counter() - t0, 2)})
        return label

    def _history(self) -> list[dict]:
        def clean(t):                                               # old citations and tables would be imitated without a tool
            t = str(t).replace(SCENARIO_LINE, "").split(FACTS_TITLE)[0].split(QUOTES_TITLE)[0]
            for fixed in (*safeguard.LEADS.values(), NOT_A_PROMISE, RUNOFF_MEANING, RUNOFF_EQUATION, FHI_MEANING, FHI_MEANING_EN):     # they would be repeated instead of calling a tool
                t = t.replace(fixed, "")
            return re.sub(r"\s*\[\d{1,2}\]", "", t).strip()[:500] or "…"
        old = self.messages[:-1][-2 * HISTORY:]
        while old and old[0].get("role") != "user":
            old = old[1:]
        return [{"role": m["role"], "content": clean(m["content"])} for m in old if m.get("role") in ("user", "assistant")]

    # ------------------------------------------------------------------------------------------ tools
    def _execute(self, calls: list[ToolCall], chat: list[dict]) -> dict | None:
        """Run the calls. Returns a finished answer only when the user must be asked something."""
        ask, refused = None, False

        def tell(name, content):
            chat.append({"role": "tool", "tool_name": name,
                         "content": content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)})

        for c in calls:
            d = self._complete_name(c.name, self.a.guard.check(c.name, c.arguments, self.turn))
            if d.action == "call" and c.name == "pcbs_indicator" and d.args.get("indicator") and not d.args.get("geography"):
                d = self._geography_asked(d)
            if d.action == "reject":
                self.rejections += not refused                      # several calls of one reply with mistakes: the model gets one more try, not none
                refused = True
                self._log(c.name, c.arguments, "rejected", d.message, 0, d)
                hint = self._places_named() if d.reason in ("schema", "name_not_from_user", "question_word", "invented_id", "invented_coordinates") else ""
                tell(c.name, {"ok": False, "error": "call_rejected", "message": d.message + hint})
                if c.name == "pcbs_indicator" and d.reason in ("name_not_from_user", "question_word", "invented_id") and isinstance(c.arguments, dict):
                    self.statistic = c.arguments                    # right question, wrong place name
                continue
            if d.action == "clarify":
                self._log(c.name, c.arguments, "clarify", d.reason, 0, d)
                p = None
                if d.reason == "ambiguous_place":
                    p = {"error": {"code": "ambiguous_place", "candidates": self.turn.unconfirmed, "message_ar":
                                   f"يوجد {len(self.turn.unconfirmed)} أماكن محتملة بهذا الاسم. أي واحد تقصد؟"}}
                ask = ask or ("guard" if p is None else "tool", c, d, p)
                tell(c.name, {"ok": False, "error": "user_must_answer", "message": d.reason})
                continue
            key = f"{c.name} {json.dumps({k: v for k, v in d.args.items() if k != 'run_id'}, ensure_ascii=False, sort_keys=True, default=str)}"
            if key in self.done:
                tell(c.name, "Already called with the same arguments. Use that result and answer now.")
                continue
            if c.name == "pcbs_indicator" and d.args.get("indicator"):
                self.evidence.statistics.add(str(d.args["indicator"]))
            if c.name == "search_documents":
                r = self._search_documents(d.args)
            else:
                r = self.a.tools.call(c.name, d.args)
                self.calls += 1
                self._log(c.name, d.args, _status(r), _summary(r), r.ms, d)
            if r.protocol_error:
                self.protocol_failures += 1
                self.errors.append({"tool": c.name, "code": "protocol", "detail": _private(r.protocol_error),
                                    "text": "تعذّر تنفيذ إحدى الأدوات (مشكلة تقنية)، لذلك قد تكون الإجابة ناقصة."})
                tell(c.name, {"ok": False, "error": "tool_failure", "message": "technical failure, no result"})
                continue
            self.done.add(key)
            p, missing = r.payload, None
            if not p.get("ok") and p["error"]["code"] == "no_forecast":
                missing, p = p, self._without_rain(c.name, d.args, p) or p
            self._learn_ids(p)
            if p.get("ok"):
                self.errors = [e for e in self.errors if e["tool"] != c.name or e["code"] == "no_forecast"]      # a missing forecast stays said
                self.payloads.append(p)
                self.places_done.add(_place_key(c.name, d.args))
                collect(self.evidence, p)
                self._remember(c.name, d.args, p)
                if missing:                                         # the next question asks for the forecast again: it may be published by then
                    self.ctx["rain_mode"], self.ctx["scenario_mm"] = "forecast", None
                tell(c.name, compose.for_model(p, self.passages if c.name == "search_documents" else None, self.queries, self.question)
                     + (prompt.NO_RAIN if missing else ""))
                if c.name == "search_places" and self.statistic and self.turn.unconfirmed:
                    self._statistic_instead(d.args.get("query"), chat)
                continue
            code = p["error"]["code"]
            tell(c.name, compose.for_model(p))
            if code == "needs_radius" and not arabic.mentions(self.question, *AREA_WORDS) and (
                    c.name in ("runoff_scenario", "area_by_class", "resolve_study_area")
                    or c.name in ("schools_near", "schools_in_area") and not arabic.mentions(self.question, r"مدرس", r"مدارس")):
                self._point_instead(c.name, d.args, chat)            # a village is a point: its own condition answers the question
                continue
            if code in ASK:
                ask = ask or ("tool", c, d, p)
                continue
            if code == "invalid_input":
                self.rejections += 1
            if code == "incompatible_geography":
                chat[-1]["content"] += self._published_here(p)
            if missing and p is not missing:                        # the repeated call has its own answer, e.g. no school within this distance
                self.errors.insert(0, {"tool": c.name, "code": code, "text": _error_text(p), "details": _short(p["error"].get("details"))})
                continue
            if missing:
                continue
            self.errors = [e for e in self.errors if e["tool"] != c.name or e["code"] == "no_forecast"]
            for day in re.findall(r"20\d\d-\d\d-\d\d", json.dumps(p["error"].get("details") or {}, default=str)):
                self.evidence.dates.add(day)                        # "no forecast for this day" may name the day
            self.errors.append({"tool": c.name, "code": code, "text": _error_text(p), "details": _short(p["error"].get("details"))})
        if ask and not [p for p in self.payloads if p.get("tool") != "search_places"]:
            return self._ask(*ask)
        if ask:                                                     # other parts of the question have results: answer them
            src, c, d, p = ask
            self.errors.append({"tool": c.name, "code": "question", "text": d.message if src == "guard" else p["error"]["message_ar"]})
        return None

    def _without_rain(self, tool: str, args: dict, failed: dict) -> dict | None:
        """No forecast is published for the day: keep everything that needs no rain (schools, distances, susceptibility).

        The same call is repeated once with the tool's own rain_mode "none". The missing forecast is always written by code next to the
        result; another day, a scenario or an archived run is never used instead. None = nothing can be said without rain."""
        details = {k: v for k, v in (failed["error"].get("details") or {}).items() if k != "static_result"}
        static = (failed["error"].get("details") or {}).get("static_result")
        ranked = tool in ("schools_in_area", "schools_near") and (args.get("sort_by") not in (None, "fhi") or (
            arabic.mentions(self.question, *RANK_WORDS) and arabic.mentions(self.question, r"جريان", r"runoff")))
        asked = self._asks_rain(tool) or ranked or args.get("group_by") == "runoff_status" or bool(details.get("requested_run_id"))
        for day in re.findall(r"20\d\d-\d\d-\d\d", json.dumps(details, default=str)):
            self.evidence.dates.add(day)                            # "no forecast for this day" may name the day
        self.evidence.no_rain = True
        entry = {"tool": tool, "code": "no_forecast", "text": _error_text(failed), "details": _short(details), "rain_asked": True}
        if entry["text"] not in [e["text"] for e in self.errors]:
            self.errors.append(entry)
        if _place_key(tool, args) in self.places_done:              # the same schools are already here, with the rain of another day
            return None
        new = {k: v for k, v in args.items() if k not in RAIN_ARGS}
        if tool == "point_query" and isinstance(static, dict) and static.get("ok"):
            self.trace[-1]["repairs"] = [*self.trace[-1].get("repairs", []), "no forecast: only the static part of the result is used"]
            p = static
        elif tool in RAIN_FREE and args.get("group_by") != "runoff_status":
            new["rain_mode"] = "none"
            if ranked:                                              # an unranked "top 5" would look like a ranking: give all of them
                new.pop("sort_by", None)
                new["limit"] = 323
                entry["text"] += " لذلك لا يمكن ترتيب المدارس حسب الجريان؛ المدارس المعروضة غير مرتبة حسبه."
            r = self.a.tools.call(tool, new)
            self.calls += 1
            self._log(tool, new, _status(r), _summary(r), r.ms, None)
            self.trace[-1]["repairs"] = ["no forecast is published for this day; the agent repeated the call without rain"]
            if r.protocol_error:
                self.protocol_failures += 1
                return None
            p = r.payload
        else:
            return None
        self.assists.append("result_without_rain")
        if not asked:                                               # nobody asked about rain: one short line, or none when there is nothing to show
            entry["rain_asked"] = False
            entry["text"] = _no_rain_note(failed) if p.get("ok") else ""
        return p

    def _asks_rain(self, tool: str) -> bool:
        """Does the question need rain? When in doubt yes: the missing forecast is then said in full."""
        q = self.question
        if self.values.dates or self.values.run_ids or self.values.rain_mm or arabic.mentions(q, *RAIN_WORDS):
            return True
        if arabic.mentions(q, *FOLLOW_UP):                          # "and 1 km?" continues a question that asked about rain
            old = [m["content"] for m in self._history() if m["role"] == "user"][-1:]
            if old and (arabic.read(old[0], self.now.date()).dates or arabic.mentions(old[0], *RAIN_WORDS)):
                return True
        return tool in ("school_profile", "point_query") and not arabic.mentions(q, *STATIC_WORDS)      # "what is the state of this school?"

    def _complete_name(self, tool: str, d: Decision) -> Decision:
        """The model wrote one word of a longer place name: no place has the short name, and the question names one that contains it."""
        if d.action != "call" or tool == "search_documents":
            return d
        name = next((v for h, k in ((d.args.get("location"), "name"), (d.args.get("area"), "name"), (d.args, "geography"), (d.args, "query"))
                     if isinstance(h, dict) and isinstance(v := h.get(k), str) and v), None)
        if not name or re.search(r"[\d:_]", name):
            return d
        longer = [x for x in arabic.name_candidates(self.question) if len(x.split()) > len(name.split()) and whole_name(arabic.plain(name), arabic.plain(x))]
        if not longer or self._exact(name):
            return d
        full = next((x for x in longer if self._exact(x)), None)
        if not full:
            return d
        return Decision("reject", reason="incomplete_name", repairs=d.repairs, message=(
            f"'{name}' is only a part of the name in the question. Use the complete name: {json.dumps({'name': full}, ensure_ascii=False)}."))

    def _exact(self, name: str) -> bool:
        return bool(((self.a.tools.call("search_places", {"query": name}).payload or {}).get("simple") or {}).get("n_exact"))

    def _places_named(self) -> str:
        """The place the user wrote, found with the gazetteer, as a hint for a model that overlooked it (names with "in" attached, dialect). Once per answer."""
        if self.hinted or self.selection or not arabic.mentions(self.question, *PROJECT_WORDS):
            return ""
        self.hinted, found = True, []
        for name in arabic.name_candidates(self.question):
            if any(name in f or f in name for f in found):
                continue
            s = (self.a.tools.call("search_places", {"query": name}).payload or {}).get("simple") or {}
            if s.get("n_exact"):
                found.append(name)
        self.rounds.append({"places_named": found})
        if not found:
            return ""
        self.assists.append("place_named_for_the_model")
        return " The user names: " + ", ".join(json.dumps({"name": f}, ensure_ascii=False) for f in found[:3]) + ". Use it as the place."

    def _statistic_instead(self, name: str, chat: list[dict]) -> None:
        """A statistic was asked with a wrong place name and the search for the right one finds several places: PCBS has its own list of
        localities, which often knows only one of them. If it knows several too, the question to the user stays."""
        new = {**{k: v for k, v in self.statistic.items() if k in ("indicator", "period")}, "geography": name}
        self.statistic = None
        r = self.a.tools.call("pcbs_indicator", new)
        self.calls += 1
        self._log("pcbs_indicator", new, _status(r), _summary(r), r.ms, None)
        self.trace[-1]["repairs"] = ["the place name of the user instead of the one the model wrote"]
        p = r.payload or {}
        if p.get("ok"):
            self.assists.append("statistic_for_the_place_asked")
            self.turn.unconfirmed = []
            self._learn_ids(p)
            self.payloads.append(p)
            collect(self.evidence, p)
            self._remember("pcbs_indicator", new, p)
            chat.append({"role": "tool", "tool_name": "pcbs_indicator", "content": compose.for_model(p)})

    def _geography_asked(self, d: Decision) -> Decision:
        """A PCBS statistic without its area: the only place the question names is used; none or several places are asked back."""
        found: dict = {}
        latin = [w for w in re.findall(r"[A-Z][\w'’-]+(?:\s+[A-Z][\w'’-]+)*", self.question) if w.split()[0] not in (*QUESTION_WORDS, "PCBS")]
        for name in [*arabic.name_candidates(self.question), *latin]:
            if any(name in f or f in name for f in found):
                continue
            s = (self.a.tools.call("search_places", {"query": name}).payload or {}).get("simple") or {}
            if any(r.get("kind") != "school" for r in (s.get("results") or [])[:s.get("n_exact") or 0]):
                found[name] = compose.place_label((s.get("results") or [{}])[0])
        if not found and arabic.mentions(self.question, *FOLLOW_UP) and (last := (self.ctx.get("last_args") or {}).get("geography")):
            found[last] = last                                          # "and how many pupils?" after a statistic of one place
        if len(found) == 1:
            name = next(iter(found))
            d.args["geography"] = name
            d.repairs.append(f"geography: '{name}' is the only place in the question")
            self.assists.append("geography_from_the_question")
            return d
        return Decision("clarify", reason="needs_geography", options=list(found)[:4], repairs=d.repairs,
                        message="لأي منطقة تريد هذه الإحصائية؟ اذكر اسم محافظة أو تجمع سكاني واحد.")

    def _published_here(self, failed: dict) -> str:
        """PCBS does not publish this statistic for this kind of area: say what it does publish there, so that the rest is not called missing."""
        place = ((failed.get("error") or {}).get("details") or {}).get("geography") or {}
        if not place.get("level"):
            return ""
        rows = (((self.a.tools.call("pcbs_indicator", {}).payload or {}).get("simple")) or {}).get("indicators") or []
        here = [x for x in rows if place["level"] in (x.get("published_levels") or [])]
        self.calls += 1
        self._log("pcbs_indicator", {}, "ok" if rows else "failed", f"{len(here)} indicators for the level {place['level']}", 0, None)
        if not here:
            return ""
        text = (f"\nNOTE: for {place.get('name_ar')} (level {place['level']}) PCBS publishes these indicators: " + ", ".join(x["indicator"] for x in here)
                + ". If the question asks for one of them, call it now.")
        if place["level"] == "locality" and arabic.mentions(self.question, r"مدرس", r"مدارس", r"school") and (own := self._schools_of_locality(place)):
            text += f" OUR list of schools (Ministry of Education 2015, not PCBS) has {own} schools in {place.get('name_ar')}; say that this is our list."
        return text

    def _schools_of_locality(self, place: dict) -> int | None:
        """PCBS has no school count per locality, the project's own school list has one: the same aggregate tool, reduced to this locality."""
        args = {"group_by": "locality", "rain_mode": "none"}
        r = self.a.tools.call("aggregate", args)
        self.calls += 1
        self._log("aggregate", args, _status(r), _summary(r), r.ms, None)
        self.trace[-1]["repairs"] = ["PCBS publishes no school count for a locality; the agent took it from the project's school list"]
        p = r.payload or {}
        groups = [g for g in (p.get("simple") or {}).get("groups") or [] if str(g.get("group")) == str(place.get("code"))] if p.get("ok") else []
        if not groups:
            return None
        p = {**p, "simple": {**p["simple"], "groups": groups, "n_groups": 1, "scope_ar": "قائمة مدارس المشروع (وزارة التربية 2015، محافظة نابلس)"}}
        self.payloads.append(p)
        collect(self.evidence, p)
        self.assists.append("schools_of_the_locality_from_our_list")
        return groups[0]["n_schools"]

    def _sources_listed(self) -> list[str]:
        """The sources of the project's data with the exact names of the catalogue: code writes them, so no name or number of a source is retold."""
        ids = next(([x.get("id") for x in (p.get("simple") or {}).get("layers") or []] for p in self.payloads if p.get("tool") == "list_layers"), [])
        lines = []
        for i in ids:
            x = ((self.a.tools.call("describe_layer", {"layer_id": i}).payload or {}).get("simple") or {}).get("layer") or {}
            if x.get("source") and not re.match(r"(?:derived|src/|Q = )", str(x["source"]), re.I):      # computed by the project itself
                lines.append(f"- {x.get('name_ar') or x.get('name_en')}: {x['source']}")
        return lines

    def _point_instead(self, tool: str, args: dict, chat: list[dict]) -> None:
        """"What happens in the village X if it rains": the model took an area tool, which needs a distance nobody asked about."""
        area = args.get("area") or args.get("location") or {}
        loc = {k: area[k] for k in ("name", "place_id", "lat", "lon", "x", "y") if k in area}
        new = {"location": loc, **{k: args[k] for k in ("rain_mode", "scenario_mm", "forecast_date") if args.get(k) is not None}}
        r = self.a.tools.call("point_query", new)
        self.calls += 1
        self._log("point_query", new, _status(r), _summary(r), r.ms, None)
        self.trace[-1]["repairs"] = [f"{tool} needs a distance and the user asked about the place itself; the agent asked for the point"]
        self.assists.append("point_instead_of_area")
        p, missing = r.payload or {}, False
        if p and not p.get("ok") and p["error"]["code"] == "no_forecast":
            missing, p = True, self._without_rain("point_query", new, p) or p
        if p.get("ok"):
            self._learn_ids(p)
            self.payloads.append(p)
            collect(self.evidence, p)
            self._remember("point_query", new, p)
            chat.append({"role": "tool", "tool_name": "point_query", "content": compose.for_model(p) + (prompt.NO_RAIN if missing else "")})
        else:
            self.errors.append({"tool": "point_query", "code": (p.get("error") or {}).get("code", "protocol"), "text": _error_text(p) if p else "تعذّر تنفيذ إحدى الأدوات."})

    def _search_documents(self, args: dict) -> ToolResult:
        """One question, one or two searches (the model's query and its English version), one merged result."""
        args = dict(args)
        english = (args.pop("query_en", None) or "").strip()
        query, note = args["query"], None
        queries = [query]
        if english and english.lower() != query.lower():
            note = documents.english_query_problem(query, english)
            if note is None:
                queries.append(english[:500])
        weights = [1.0] * len(queries)
        for extra, weight in (*((q, 2.0) for q in documents.term_queries(self.question)), (documents.technical_query(self.question + " " + query), 1.0)):
            if extra and extra.lower() not in (q.lower() for q in queries):      # the terms the user wrote count more than a free translation
                queries.append(extra)
                weights.append(weight)
        self.evidence.searched = True
        results, broken, used = [], None, []
        for q, weight in zip(queries, weights):
            r = self.a.tools.call("search_documents", {"query": q, "k": 10})
            self.calls += 1
            self._log("search_documents", {"query": q, "k": 10}, _status(r), _summary(r), r.ms, None)
            if r.protocol_error:
                broken = r
            else:
                results.append(r.payload)
                used.append(weight)
        if not results:
            return broken
        found, report = documents.fuse(results, weights=used, equation=documents.asks_equation(self.question))
        self.fusion = {"queries": queries, "english_query_rejected": note, **report}
        if not found:
            bad = next((r for r in results if not r.get("ok") and r["error"]["code"] != "no_results"), None)
            return ToolResult(bad or {"ok": False, "tool": "search_documents", "query": {"query": query}, "error": {
                "code": "no_results", "message_en": "The indexed documents do not cover this question.", "message_ar": ""}})
        known = {x["chunk_id"] for x in self.passages}
        self.passages += [p for p in found if p["chunk_id"] not in known]
        self.evidence.passages = dict(enumerate(self.passages, 1))
        self.queries += queries
        base = next(r for r in results if r.get("ok"))
        return ToolResult({**base, "simple": {"passages": found}, "technical": {"passages": [
            {"chunk_id": p["chunk_id"], "doc_id": p["doc_id"], "page": p.get("page")} for p in found]}})

    def _log(self, tool, args, status, summary, ms, decision) -> None:
        item = {"tool": tool, "arguments": _short(args), "result_summary": summary, "status": status, "duration_ms": ms}
        if decision is not None and decision.repairs:
            item["repairs"] = decision.repairs
        if decision is not None and decision.reason:
            item["reason"] = decision.reason
        self.trace.append(item)

    def _learn_ids(self, p: dict) -> None:
        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("place_id", "school_id", "pcbs_code", "geography_code") and isinstance(v, str):
                        self.turn.seen_ids.add(v)
                    elif k in ("name_ar", "name_en", "place_ar", "geography_name_ar") and isinstance(v, str):
                        self.turn.seen_names.add(v)
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(p.get("simple"))
        walk((p.get("error") or {}).get("candidates"))

    # ------------------------------------------------------------------------------------------ context
    def _remember(self, tool: str, args: dict, p: dict) -> None:
        ctx, s, q = self.ctx, p.get("simple") or {}, p.get("query") or {}
        if tool == "search_documents":
            ctx["last_search"] = self.question[:200]
        if tool in ("list_layers", "describe_layer", "search_documents"):
            return
        ctx["last_tool"], ctx["last_args"] = tool, {k: v for k, v in args.items() if k != "run_id"}
        area = q.get("area_normalized") or {}
        loc = q.get("location_normalized") or area
        label = s.get("place_ar") or s.get("area_label_ar") or s.get("area_ar")
        if loc.get("place_id"):
            ctx["place_id"], ctx["place_label"] = loc["place_id"], label
            if label:
                state.remember_places(ctx, [(loc["place_id"], label)])
        elif s.get("school_id"):
            ctx["place_id"], ctx["place_label"] = s["school_id"], s.get("name_ar") or s.get("name_en")
        elif label:
            ctx["place_id"], ctx["place_label"] = None, label
        if area and area.get("type") != "polygon":
            ctx["area"] = area
        if q.get("radius_m") or area.get("radius_m"):
            ctx["radius_m"] = q.get("radius_m") or area.get("radius_m")
        if isinstance(s.get("schools"), list) and s["schools"]:      # area tools use the same key for a summary
            rows = [compose.school_row(x) for x in s["schools"]]
            state.remember_list(ctx, [(r["school_id"], r["name"]) for r in rows])
            state.remember_places(ctx, [(r["school_id"], r["name"]) for r in rows[:10]])
        elif s.get("school_id"):
            state.remember_places(ctx, [(s["school_id"], s.get("name_ar") or s.get("name_en"))])
        if tool == "search_places":
            self.turn.unconfirmed = list(s.get("results") or []) if s.get("resolution") in ("ambiguous", "needs_confirmation") else []
            found = [(r.get("place_id"), compose.place_label(r)) for r in (s.get("results") or [])[:6]]
            state.remember_places(ctx, found)
            if len(found) > 1:
                state.remember_list(ctx, found)
        rain = s.get("rain_source") or {}
        if rain.get("mode") == "scenario":
            ctx["rain_mode"], ctx["scenario_mm"], ctx["forecast_date"] = "scenario", rain.get("rain_mm"), None
        elif rain.get("mode") == "forecast":
            ctx["rain_mode"], ctx["scenario_mm"] = "forecast", None
            if rain.get("is_tomorrow"):
                ctx["run_id"] = ((p.get("technical") or {}).get("rain") or {}).get("run_id")
                ctx["run_day"], ctx["forecast_date"] = rain.get("forecast_day"), None
            else:
                ctx["forecast_date"] = rain.get("forecast_day")

    # ------------------------------------------------------------------------------------------ asking the user
    def _ask(self, src, call, decision, payload) -> dict:
        if src == "guard":
            if decision.reason == "needs_rain":
                self.ctx["pending"] = {"kind": "rain", "tool": call.name, "args": dict(call.arguments), "question": self.question}
            return self.result("clarify", decision.message, decision.options)
        e = payload["error"]
        pending = {"tool": call.name, "args": {k: v for k, v in decision.args.items() if k != "run_id"}, "question": self.question}
        if e["code"] == "needs_radius":
            self.ctx["pending"] = {"kind": "radius", **pending}
            return self.result("clarify", e["message_ar"], ["500 م", "1 كم", "2 كم"])
        labels = compose.unique_labels(e.get("candidates") or [])
        self.ctx["pending"] = {"kind": "place", **pending,
                               "options": {l: c.get("place_id") or c.get("geography_code") or c.get("code") for l, c in labels[:10]}}
        state.remember_places(self.ctx, [(c.get("place_id"), l) for l, c in labels[:10]])
        state.remember_list(self.ctx, [(c.get("place_id") or c.get("geography_code") or c.get("code"), l) for l, c in labels[:10]])
        text = e["message_ar"]
        if len(labels) > 4:
            text += " ومن الأماكن الأخرى: " + "؛ ".join(l for l, _ in labels[4:8]) + "."
        return self.result("clarify", text, [l for l, _ in labels])

    def _same_with_other_rain(self) -> ToolCall | None:
        """"And tomorrow?" after a scenario: the previous call with the rain of this question (the guard checks it like any other call)."""
        tool, args = self.ctx.get("last_tool"), self.ctx.get("last_args") or {}
        if not safeguard.only_changes_rain(self.question) or "rain_mode" not in args:
            return None
        new = {k: v for k, v in args.items() if k not in RAIN_ARGS}
        if self.values.rain_mm:
            return ToolCall(tool, new | {"rain_mode": "scenario", "scenario_mm": next(iter(self.values.rain_mm))})
        tomorrow = (self.now.date() + timedelta(days=1)).isoformat()
        day = next((str(d) for d in self.values.dates), tomorrow)
        return ToolCall(tool, new | {"rain_mode": "forecast"} | ({} if day == tomorrow else {"forecast_date": day}))

    def _nothing_meant(self) -> bool:
        """A question with question words and pronouns only, at the start of a conversation and with nothing selected on the map."""
        earlier = [str(m["content"]) for m in self.messages if m.get("role") == "user"][:-1]
        return (safeguard.names_no_subject(self.question) and not self.selection and not any(self.ctx.get(k) for k in ("selection", "last_tool", "last_search", "listed", "place_id"))
                and all(safeguard.names_no_subject(x) or arabic.mentions(x, *SMALL_TALK) for x in earlier))

    def _ask_subject(self) -> dict:
        count = arabic.mentions(self.question, r"(?<!\w)(?:و)?(?:كم|قديش|عدد)", r"\bhow many\b", r"\bnumber\b")
        text = "سؤالك لا يحدد عن ماذا تسأل. " + ("ما الذي تريد معرفة عدده؟" if count else "اذكر المدرسة أو المكان أو المصطلح الذي تقصده.")
        if not re.search(r"[\u0600-\u06FF]", self.question):
            text += "\n\nYour question does not say what it is about. " + ("What should be counted?" if count else "Please name the school, the place or the term you mean.")
        self.assists.append("asked_for_the_subject")
        return self.result("clarify", text, ["كم عدد المدارس في محافظة نابلس؟", "كم مدرسة في كل فئة من فئات القابلية للفيضان؟", "كم مدرسة عندها جريان محسوب غدًا؟"] if count else [],
                           grounding={"assists": self.assists, "removed_sentences": [], "fixed_answer": []}, model=self._model_info())

    def _fhi_explained(self, chat: list) -> dict | None:
        """"What is the FHI?": the project's definition after its source, with the sentence of the paper; no text of the model."""
        asked, runoff = safeguard.asks_fhi_meaning(self.question)
        if not asked or self.values.dates:
            return None
        self.assists.append("fixed_explanation")
        texts = [FHI_MEANING if re.search(r"[\u0600-\u06FF]", self.question) else FHI_MEANING_EN] + ([RUNOFF_MEANING] if runoff else [])
        self._execute([ToolCall("search_documents", {"query": self.question[:500]})], chat)
        quotes = []
        for n, p in self.evidence.passages.items():
            if "shadeed_2019" in str(p.get("chunk_id")) and (m := re.search(r"Each input grid \(factor\) is multiplied by its assigned weight and the results are summed|nine factors were identified",
                                                                            re.sub(r"\s+", " ", p.get("passage") or ""))):
                quotes.append(f"- [{n}] «{m[0]}»")
        if quotes:
            texts.append(QUOTES_TITLE + "\n" + "\n".join(quotes))
        return self.result("ok", "\n\n".join(texts), grounding={"assists": self.assists, "removed_sentences": [], "fixed_answer": []}, model=self._model_info())

    def _runoff_explained(self, chat: list) -> dict | None:
        """"What does runoff mean?", "what is the equation?": the project's own words and the closest passage of its source; no text of the model."""
        texts = [t for t, asked in ((RUNOFF_MEANING, safeguard.asks_runoff_meaning(self.question)), (RUNOFF_EQUATION, safeguard.asks_equation(self.question))) if asked]
        if not texts or re.search(r"\d", arabic.digits(self.question)) or self.values.dates or safeguard.asks_texts(self.question):
            return None                                             # also asks for a result or for what a document says: the normal way
        self.assists.append("fixed_explanation")
        self._execute([ToolCall("search_documents", {"query": self.question[:500]})], chat)
        source = next(((n, p) for n, p in self.evidence.passages.items() if "NRCS" in json.dumps(p, ensure_ascii=False) and "runoff" in str(p.get("passage")).lower()), None)
        if source:
            texts.append(QUOTES_TITLE + f"\n- [{source[0]}] «{documents.snippet(source[1].get('passage'), self.queries, 350)}»" if RUNOFF_MEANING in texts
                         else f"المرجع: NRCS, National Engineering Handbook, Part 630, Chapter 10 [{source[0]}]")       # a formula is damaged in extracted text
        return self.result("ok", "\n\n".join(texts), grounding={"assists": self.assists, "removed_sentences": [], "fixed_answer": []}, model=self._model_info())

    def _forecast_explained(self, chat: list) -> dict | None:
        """"Which forecast is used, for which day, from where?": read from the record of the published forecast, never from documents or the model."""
        if not safeguard.asks_forecast_record(self.question) or self.selection:
            return None
        days = [str(x) for x in self.values.dates if x != self.now.date() + timedelta(days=1)]
        if len(days) > 1 or arabic.name_candidates(self.question) and self._names_a_place():
            return None
        self.assists.append("forecast_record")
        before = json.loads(json.dumps(self.ctx, default=str))
        self._execute([ToolCall("aggregate", {"group_by": "runoff_status", "rain_mode": "forecast", **({"forecast_date": days[0]} if days else {})})], chat)
        self.trace[-1]["repairs"] = ["a question about the forecast itself: the agent read the record of the published forecast"]
        self.ctx.update(before)                                     # the schools behind this call are not what the user asked about
        p = next((p for p in self.payloads if p.get("tool") == "aggregate"), None)
        text = compose.forecast_record(p) if p else None
        if not text:
            return self.result("ok", "\n\n".join(e["text"] for e in self.errors if e["text"]) or NO_RESULT,
                               grounding={"assists": self.assists, "removed_sentences": [], "fixed_answer": []}, model=self._model_info())
        self.payloads = [{**p, "simple": {"rain_source": p["simple"]["rain_source"]}, "geometry": None,
                          "sources": [s for s in p.get("sources") or [] if s.get("key") == "forecast"],
                          "limitations": [x for x in p.get("limitations") or [] if x.get("key") in FORECAST_LIMITS]}]
        return self.result("ok", text, grounding={"assists": self.assists, "removed_sentences": [], "fixed_answer": []}, model=self._model_info())

    def _names_a_place(self) -> bool:
        return any(self._exact(x) for x in arabic.name_candidates(self.question))

    def _resume(self) -> ToolCall | None:
        """The answer to our own question (a button or a short reply) completes the waiting call."""
        p, reply = self.ctx.get("pending"), self.question
        self.ctx["pending"] = None
        if not isinstance(p, dict) or not isinstance(p.get("args"), dict):
            return None
        args, kind = json.loads(json.dumps(p["args"])), p.get("kind")
        v = arabic.read(reply, self.now.date())
        short = len(reply.split()) <= 6
        if kind == "place":
            pick = (p.get("options") or {}).get(reply.strip())
            if not pick and short and len(at := arabic.positions(reply)) == 1 and (item := state.listed_item(self.ctx, at[0])) and item[0] in p["options"].values():
                pick, reply = item                                   # "the second one" instead of a button
            if not pick:
                return None
            for key in ("location", "area", "school", "geography"):
                if key not in args:
                    continue
                old = args[key]
                if key == "location":
                    args[key] = {"place_id": pick}
                elif key == "area":
                    radius = old.get("radius_m") if isinstance(old, dict) else None
                    args[key] = ({"type": "governorate", "pcode": pick[4:]} if pick.startswith("gov:")
                                 else {"type": "place", "place_id": pick, **({"radius_m": radius} if radius else {})})
                else:
                    args[key] = pick
            state.remember_places(self.ctx, [(pick, reply.strip())])
            if not p.get("tool"):                                    # only the place was open: the model continues with it
                self.question = f"{p.get('question', '')} (المكان المقصود: {reply.strip()}، place_id = {pick})"
                return None
        elif kind == "radius" and short and (v.distances_m or len(v.bare) == 1):
            r = next(iter(v.distances_m or v.bare))
            if isinstance(args.get("area"), dict):
                args["area"]["radius_m"] = r
            else:
                args["radius_m"] = r
        elif kind == "rain" and short and (v.rain_mm or len(v.bare) == 1):
            args["rain_mode"], args["scenario_mm"] = "scenario", next(iter(v.rain_mm or v.bare))
        else:
            return None
        self.question = f"{p.get('question', '')} — {reply}"
        return ToolCall(p["tool"], args)

    # ------------------------------------------------------------------------------------------ the answer
    def _finish(self, text: str) -> dict:
        ask = self._which_place()
        if ask:
            return ask
        if getattr(self, "checked_text", None) == text and text:
            kept, removed, claims = self.checked                     # checked a moment ago, with the same evidence
        else:
            kept, removed, claims = self._clean(text)
        no_tool = not self.payloads and not self.errors
        if no_tool and text and not _only_asks(kept) and not arabic.mentions(self.question, *SMALL_TALK):
            if self.route not in ("greeting", "ask_user"):          # statements without any result are never shown
                if kept:
                    removed.append({"sentence": kept, "problems": ["no tool result behind the answer"]})
                kept = OUTSIDE if self.route == "outside_project" else NO_RESULT
        kept = tidy(kept)
        first, _, rest = kept.partition("\n")
        if rest.strip() and first.strip().endswith("؟") and len(set(arabic.plain(first).split()) & set(arabic.plain(self.question).split())) > 0.6 * len(first.split()):
            kept = rest.strip()                                     # the model repeated the question first
        main = [p for p in self.payloads if p.get("tool") != "search_places"] or self.payloads
        if any(p.get("tool") == "describe_layer" for p in main):            # the list was only the way to the layer asked about
            main = [p for p in main if p.get("tool") != "list_layers"]
        facts = list(dict.fromkeys(x for p in main for x in compose.headline(p)))
        data = [p for p in self.payloads if p.get("tool") != "search_documents"]
        fixed, replaced = self._sensitive(data, no_tool), ""
        if fixed:                                                   # flood, safety, probability, arriving water, closing: the answer is built by code
            self.assists.append("fixed_answer")
            mixed = bool(data) and safeguard.other_parts(self.question)      # the other part keeps its checked results: sentences with a number
            own = [s for s in split_sentences(kept) if not (re.search(r"\[\d{1,2}\]", s) and self.passages) and not (no_tool and _only_asks(s))
                   and not (mixed and re.search(r"\d", re.sub(r"\[\d+\]|NBL-\d+|^\s*\d+[.)]", "", arabic.digits(s))) and not safeguard.unsupported(s))]
            replaced, kept = " ".join(own), "\n".join(s for s in split_sentences(kept) if s not in own)
            facts = safeguard.result_lines([p for p in main if p.get("tool") != "search_documents"])
        listed = self._sources_listed() if not fixed and safeguard.asks_sources(self.question) else []
        if listed:
            self.assists.append("sources_listed_by_code")
            replaced, facts = kept, [x for p in main if p.get("tool") not in ("list_layers", "describe_layer") for x in compose.headline(p)]
            kept = "\n".join(s for s in split_sentences(kept) if re.search(r"\[\d{1,2}\]", s) and self.passages)
        codes = {x.removeprefix("forbidden claim: ") for r in removed for x in r["problems"]}
        meaning = [t for t, wanted in ((RUNOFF_MEANING, safeguard.asks_runoff_meaning(self.question) or "water_from_soil" in codes),
                                       (RUNOFF_EQUATION, safeguard.asks_equation(self.question) or "own_formula" in codes)) if wanted]
        has_number = bool(re.search(r"\d", re.sub(r"\[\d+\]", "", arabic.digits(kept))))
        has_cite = bool(re.search(r"\[\d{1,2}\]", kept))
        nothing = bool(self.passages) and any(verify.nothing_found(s) for s in split_sentences(kept))
        direct = None                                               # "yes", "partly", "no" or "unknown"
        if kept and has_cite and not nothing and not data:          # every sentence is in the sources, but is it what was asked?
            t0 = time.perf_counter()
            direct = verify.answers_question(self.a.model, self.question, kept)
            self.rounds.append({"answers_question": direct, "seconds": round(time.perf_counter() - t0, 2)})
        parts, fallback, options, status = [], None, [], "ok"
        if direct in NOT_THE_ANSWER and not meaning:
            parts.append(NOT_THE_ANSWER[direct])
        if kept and (data or has_cite or nothing or not self.passages):
            parts.append(kept)
        if counts := [] if fixed else counts_asked(self.question, kept, self.evidence):      # the class that was asked about, also when it has no school
            self.assists.append("class_count_by_code")
            parts.insert(0, "\n".join(f"عدد المدارس في فئة القابلية «{compose.CLASS_AR[compose.CLASS_BY_EN[c.capitalize()]]}»: {n} من أصل {total}." for c, n, total in counts))
        if listed:
            parts.insert(0, SOURCES_TITLE + "\n\n" + "\n".join(listed))
        parts = meaning + parts                                     # the definition and the equation are the project's own, with their source
        note = safeguard.lead(fixed) if fixed else self._own_sentence(kept, removed, data)
        if fixed:
            parts.insert(0, note)
        elif note:
            parts.insert(0, note) if note.endswith(NOT_A_DEPTH) or note == FLOOD_UNKNOWN or "verdict_removed" in self.assists else parts.append(note)
        quotes = {}
        for c in claims:
            if c.get("verdict") == "supported" and c.get("by") != "formula" and f"[{c['passage']}]" in kept:
                quotes.setdefault(c["passage"], c["quote"])
        if quotes and has_cite:
            parts.append(QUOTES_TITLE + "\n" + "\n".join(f"- [{n}] «{q}»" for n, q in sorted(quotes.items())))
        lost = [r for r in removed if r["problems"] != [NO_FORECAST_CLAIM]]         # what those say is written by code anyway
        no_area = (arabic.mentions(self.question, r"مساح", r"\barea\b") and any(p.get("tool") == "area_by_class" for p in data)
                   and not re.search(r"كم\s*(?:²|2|مربع)|دونم|هكتار|كيلومتر\w*\s+مربع", kept))       # asked for areas, answered with percentages only
        if data and facts and (fixed or not kept or lost or not has_number or no_area):
            fallback = "facts_added"
            parts.append(FACTS_TITLE + "\n\n" + compose.with_hectares(_lines(facts), self.question))
        if self.passages and not has_cite and not nothing and not meaning and not fixed:
            fallback = "quotes_added"
            quotes = [f"[{n}] {documents.snippet(p.get('passage'), self.queries, 350)}"
                      for n, p in list(self.evidence.passages.items())[:2]]
            parts.append("لم أتمكن من صياغة إجابة موثّقة من الوثائق. هذه أقرب المقاطع بنصها الأصلي:\n\n" + "\n\n".join(quotes))
        if not self.payloads and any(e["code"] in EXACT for e in self.errors):
            parts = [safeguard.lead(fixed)] if fixed else []                                              # the exact message, not a paraphrase
        if self.evidence.no_rain and arabic.mentions(self.question, *SAFETY_WORDS) and NOT_A_PROMISE not in " ".join(parts):
            parts.append(NOT_A_PROMISE)                             # "is it safe?" is never left open because a forecast is missing
        if (gap := compose.missing_fhi(data)) and gap not in " ".join(parts):
            parts.append(gap)                                       # a place without FHI data: always said by code, never left to the model
        if note := compose.schools_outside_list(data):
            parts.append(note)                                      # otherwise "farther than 500 m of a school" would be wrong outside Nablus
        for e in self.errors:
            if e["text"] and e["text"] not in " ".join(parts):
                parts.append(e["text"])
        if not parts:
            status = "clarify"
            parts = ["لم أتمكن من فهم المطلوب بدقة. هل يمكنك ذكر المكان أو المدرسة وما تريد معرفته؟"]
        elif not self.payloads and self.errors:
            codes = {e["code"] for e in self.errors}
            status = ("error" if codes <= {"data_unavailable", "internal_error", "protocol"}
                      else "clarify" if codes & {"too_large", "question"} else "ok")
        elif not self.payloads and _only_asks(kept):
            status = "clarify"
        missing = [e for e in self.errors if e["code"] == "no_forecast" and e.get("rain_asked", True)]
        if missing and status == "ok":                              # the user decides what to look at instead
            options = list(dict.fromkeys(["سيناريو افتراضي: 50 ملم", *(
                f"توقع يوم {day}" for e in missing if (day := ((e.get("details") or {}).get("latest_available") or {}).get("forecast_day")))]))
        grounding = {"model_text": self.raw_text, "first_text": self.first_text, "assists": self.assists, "removed_sentences": removed, "fixed_answer": fixed, "replaced_text": replaced, "fallback": fallback, "document_claims": claims, "answers_question": direct,
                     "cited": sorted({int(n) for n in re.findall(r"\[(\d{1,2})\]", kept)})}
        grounding["cited_documents"] = [self.evidence.passages[n].get("chunk_id") for n in grounding["cited"] if n in self.evidence.passages]
        return self.result(status, "\n\n".join(parts), options, grounding=grounding, model=self._model_info())

    def _sensitive(self, data: list, no_tool: bool) -> list[str]:
        """The decisions the question asks for that the system may not make ([] = ordinary question, or only documents were asked)."""
        before = [str(m["content"]) for m in self.messages if m.get("role") == "user"][:-1]
        found = safeguard.topics(self.question, before[-1] if before else "")
        if no_tool and self.route == "outside_project" and not arabic.mentions(self.question, *PROJECT_WORDS):
            return []
        return found if data or self.errors or no_tool or {"closure", "safety"} & set(found) else []

    def _own_sentence(self, kept: str, removed: list, data: list) -> str | None:
        """The project's fixed sentence, when a claim about depth or safety was removed or the user asks whether runoff is a water level."""
        if not data:
            return None
        codes = {p for r in removed for p in r["problems"]}
        runoff = any(f.topic == "runoff" for f in self.evidence.facts)
        if runoff and ("forbidden claim: depth" in codes or arabic.mentions(self.question, *DEPTH_WORDS)) and not re.search(
                r"(?:ليس|ليست|لا\s+(?:يعني|يمثل|يساوي))\s+(?:\w+\s+){0,4}[\"«“]?(?:ارتفاع|عمق|منسوب)", arabic.plain(kept)):
            return ("لا. " if arabic.mentions(self.question, *DEPTH_WORDS) else "") + NOT_A_DEPTH
        if codes & {f"forbidden claim: {c}" for c in ("safety", "no_risk", "no_flood", "will_flood", "flood_outcome", "flood_claim", "danger_claim", "safety_claim",
                                                      "chance_claim", "closure_claim", "impact_claim", "water_arrival")} or (
                "verdict_removed" in self.assists):
            return NOT_A_PROMISE
        return None

    def _model_info(self) -> dict:
        try:
            return self.a.model.describe()
        except ModelError:
            return {}


# ---------------------------------------------------------------------------------------------- small helpers
def _lines(facts: list[str]) -> str:
    """Markdown: list items on following lines, other facts as separate paragraphs."""
    return re.sub(r"\n\n(?=- )", "\n", "\n\n".join(facts))


def _asks(text: str) -> bool:
    return text.rstrip("*_ \n").endswith(("؟", "?"))


def _only_asks(text: str) -> bool:
    """A question to the user, not an answer that happens to end with one."""
    return _asks(text) and len(split_sentences(text)) <= 2 and len(text) < 250


def _place_key(tool: str, args: dict) -> str:
    """The call without its rain: the same schools or place for every day and every scenario."""
    return f"{tool} {json.dumps({k: v for k, v in args.items() if k not in (*RAIN_ARGS, 'limit', 'sort_by')}, ensure_ascii=False, sort_keys=True, default=str)}"


def _status(r: ToolResult) -> str:
    if r.protocol_error:
        return "failed"
    return "ok" if r.payload.get("ok") else r.payload["error"]["code"]


def _summary(r: ToolResult) -> str:
    if r.protocol_error:
        return _private(r.protocol_error)
    p = r.payload
    if not p.get("ok"):
        return p["error"].get("message_en") or p["error"]["code"]
    s = p["simple"]
    text = s.get("message_ar") or (f"{len(s['passages'])} passages" if "passages" in s else (compose.headline(p) or ["ok"])[0])
    warn = p.get("warnings") or []
    return text + (f" [warnings: {', '.join(warn)}]" if warn else "")


def _private(text: str) -> str:
    """No home folder in anything shown to a user: Windows, Linux and macOS (C:\\Users\\x, /home/x, /Users/x, /root)."""
    t = re.sub(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s'\"]+", "~", str(text))
    return re.sub(r"(?<![\w.~])(?:/home/[^/\s'\"]+|/Users/[^/\s'\"]+|/root)(?=[/\s'\"]|$)", "~", t)[:400]


def _short(x):
    """A copy without long lists (polygon coordinates, hundreds of rows)."""
    if isinstance(x, dict):
        return {k: _short(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_short(v) for v in x] if len(x) <= 20 else [_short(v) for v in x[:5]] + [f"... {len(x)} items"]
    return x


def _json_safe(x):
    return json.loads(json.dumps(x, ensure_ascii=False, default=str))


_LOCK = threading.Lock()
_AGENT: Agent | None = None


def get_agent() -> Agent:
    """The shared agent of this process: one MCP server, one model, settings from the environment."""
    global _AGENT
    if _AGENT is None:
        cfg = settings.load()
        _AGENT = Agent(create(cfg), McpTools(cfg.tool_timeout_s), cfg)
    return _AGENT


def answer(messages: list[dict], selection: dict | None = None, context: dict | None = None) -> dict:
    """The interface entry point. One question at a time: a 4 GB graphics card serves one model request at a time."""
    with _LOCK:
        return get_agent().answer(messages, selection, context)
