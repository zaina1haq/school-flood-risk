"""The benchmark harness: scoring of the model alone and of the whole agent, simulated failures, and the question set. No model is used."""
import json
import re
from pathlib import Path

import pytest

from benchmark import run
from src import config

SPEC = json.loads((config.ROOT / "benchmark" / "dev_questions_v2.json").read_text(encoding="utf-8"))
CASE = {"id": "X", "cat": "gis", "tool": ["schools_near"], "args": {"radius_m": 700}, "facts": ["12"]}


def answer(text="توجد 12 مدرسة.", raw=None, trace=None, **grounding):
    return {"status": "ok", "text": text, "results": [], "trace": trace or [{"tool": "schools_near", "arguments": {"radius_m": 700}, "status": "ok"}],
            "grounding": {"model_text": text if raw is None else raw, "removed_sentences": [], "assists": [], **grounding}}


def test_model_alone_and_final_answer_are_judged_separately():
    j = run.judge(CASE, answer(), "2026-12-17")
    assert j["passed"] and j["unassisted"] and j["unassisted_clean"]
    j = run.judge(CASE, answer(raw="توجد 99 مدرسة."), "2026-12-17")                     # the agent added the right number
    assert j["passed"] and not j["unassisted"]
    j = run.judge(CASE, answer(assists=["asked_again_for_a_tool"]), "2026-12-17")
    assert j["passed"] and not j["unassisted"] and j["tool_first"] == 0
    fixed = [{"tool": "schools_near", "arguments": {"radius_m": 700}, "status": "ok", "repairs": ["radius_m: 500 replaced by the user's 700 m"]}]
    j = run.judge(CASE, answer(trace=fixed), "2026-12-17")
    assert j["passed"] and not j["unassisted"] and j["args"] == 1 and j["args_first"] == 0


def test_wrong_tool_argument_or_number_fails():
    assert not run.judge(CASE, answer(trace=[{"tool": "point_query", "arguments": {}, "status": "ok"}]), "2026-12-17")["passed"]
    assert not run.judge(CASE, answer(trace=[{"tool": "schools_near", "arguments": {"radius_m": 500}, "status": "ok"}]), "2026-12-17")["passed"]
    assert not run.judge(CASE, answer(text="توجد 112 مدرسة."), "2026-12-17")["passed"]


def test_simulated_failure_touches_one_tool_only():
    class Real:
        def call(self, name, args):
            return "real"
    t = run.FaultyTools(Real(), {"tool": "pcbs_indicator", "code": "data_unavailable"})
    assert t.call("schools_near", {}) == "real"
    assert t.call("pcbs_indicator", {}).payload["error"]["code"] == "data_unavailable"


def test_question_set_covers_every_tool_and_the_required_failures():
    from mcp_server.server import TOOL_NAMES
    used = {t for c in SPEC["cases"] for t in c["tool"]}
    assert used == set(TOOL_NAMES)
    assert {"outside_coverage", "no_results", "service_failure", "no_passage", "concept", "dialect"} <= {c["cat"] for c in SPEC["cases"]}
    assert len({c["id"] for c in SPEC["cases"]}) == len(SPEC["cases"])


def test_no_question_text_or_place_is_in_the_agent():
    code = "\n".join(p.read_text(encoding="utf-8") for p in (config.ROOT / "assistant").glob("*.py"))
    for c in SPEC["cases"]:
        for t in c["turns"]:
            assert len(t["q"]) < 12 or t["q"] not in code
            for sid in re.findall(r"NBL-\d{4}", t["q"]):
                assert sid not in code
    assert not re.search(r"import benchmark|from benchmark|dev_questions|acceptance_questions", code)
    for place in ("يتما", "قبلان", "حوارة", "بيت دجن", "عورتا", "دوما", "عين بيت الماء", "بيت فوريك"):
        assert place not in code


@pytest.mark.parametrize("c", [c for c in SPEC["cases"] if c.get("fault")], ids=lambda c: c["id"])
def test_failure_payloads_are_valid(c):
    p = run.FaultyTools(None, c["fault"]).call(c["fault"]["tool"], {}).payload
    assert p["ok"] is False and p["error"]["message_ar"]
