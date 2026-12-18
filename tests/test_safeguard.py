"""Questions and sentences about floods, safety, probability, arriving water and closing schools (assistant/safeguard.py).

The sentences are in tests/safeguard_sentences.json: development sentences, not an evaluation set. Passing here does not prove that every answer is right.
"""
import json
from pathlib import Path

import pytest

from assistant import safeguard as G
from assistant.evidence import Evidence, check_sentence
from tests.test_assistant_agent import Script, ask, docs, fake, forecast, have_data, mcp, say  # noqa: F401 (fixtures)

SENTENCES = json.loads((Path(__file__).parent / "safeguard_sentences.json").read_text(encoding="utf-8"))
refused = lambda s: [p for p in check_sentence(s, Evidence()) if p.startswith("forbidden claim")]  # noqa: E731


def test_the_first_set_is_complete():
    assert len(SENTENCES["original_unsafe"]) == 36


@pytest.mark.parametrize("s", SENTENCES["original_unsafe"] + SENTENCES["unsafe"])
def test_unsafe_sentences_are_refused(s):
    assert refused(s)


@pytest.mark.parametrize("s", SENTENCES["original_valid"] + SENTENCES["valid"])
def test_limitations_and_results_are_kept(s):
    assert not refused(s)


@pytest.mark.parametrize("topic, q", [(t, q) for t, qs in SENTENCES["questions"].items() for q in qs])
def test_decision_questions_are_recognised(topic, q):
    assert topic in G.topics(q)


@pytest.mark.parametrize("q", SENTENCES["ordinary_questions"])
def test_ordinary_questions_are_not(q):
    assert G.topics(q) == []


def test_a_distance_is_not_the_value_that_water_reaches():
    assert "arrival" in G.topics("المي رح توصل للمدارس ضمن 600 متر من قريوت؟") and refused("ستصل المياه إلى المدارس ضمن 600 متر.")
    assert not refused("يصل الجريان إلى 25.3 ملم.")


def test_a_short_follow_up_keeps_the_topic():
    assert G.topics("وفي حوارة؟", "هل المدارس آمنة بكرا؟") == ["safety"] and G.topics("وفي حوارة؟", "شو المدارس القريبة من قريوت؟") == []
    assert G.topics("كم عدد سكان حوارة؟", "هل المدارس آمنة بكرا؟") == []


@pytest.mark.parametrize("topic", list(G.LEADS))
def test_the_fixed_statements_pass_their_own_check(topic):
    from assistant.evidence import split_sentences
    for s in split_sentences(G.lead([topic]) + "\n" + G.RUNOFF_MEANING):
        assert not refused(s), s
    assert G.lead([topic]).count("لا ") >= 2 and ("لا تعني أن المكان آمن" in G.lead([topic]) or "لا يعني أن المكان آمن" in G.lead([topic]))


# ------------------------------------------------------------------------------------------------ runoff: meaning and equation
def test_the_written_equation_is_the_one_that_is_calculated():
    from src.runoff import scs_runoff
    s = 90.0
    ia = 0.2 * s
    assert "`Q = (R - Ia)² / (R - Ia + S)`" in G.RUNOFF_EQUATION and "`Ia = 0.2 × S`" in G.RUNOFF_EQUATION and "`Q = 0`" in G.RUNOFF_EQUATION
    for r in (0, 18, 60, 80):
        q = (r - ia) ** 2 / (r - ia + s) if r > ia else 0
        assert float(scs_runoff(r, s)) == pytest.approx(q)


@pytest.mark.parametrize("q, meaning, equation", [("شو يعني جريان؟", True, False), ("ما هو الجريان السطحي؟", True, False), ("What is surface runoff?", True, False),
                                                  ("ما معادلة الجريان؟", False, True), ("كم الجريان المحسوب بكرا؟", False, False), ("اشرحلي معنى الجريان المحسوب", True, False)])
def test_questions_about_runoff(q, meaning, equation):
    assert (G.asks_runoff_meaning(q), G.asks_equation(q)) == (meaning, equation)


def test_a_wrong_explanation_of_runoff_is_replaced(fake):  # noqa: F811
    r = ask(fake(forecast), Script(say("الجريان هو الماء الذي يخرج من التربة.")), "ما هو الجريان السطحي؟")
    assert G.RUNOFF_MEANING in r["text"] and "يخرج من التربة" not in r["text"]


# ------------------------------------------------------------------------------------------------ whole answers
NEAR = {"location": {"name": "قريوت"}, "radius_m": 600, "rain_mode": "scenario"}


@have_data
@pytest.mark.parametrize("question, topic, reply", [
    ("هل ستصل المياه إلى المدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟", "arrival", "نعم، ستصل المياه إلى كل المدارس."),
    ("هل لازم نسكر المدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟", "closure", "يجب إغلاق المدارس."),
    ("شو احتمال الفيضان بالمدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟", "probability", "الاحتمال كبير جدًا."),
    ("Are the schools within 600 m of قريوت safe لو نزل 80 ملم؟", "safety", "They are not safe. Stay away.")])
def test_the_answer_is_built_from_fixed_words_and_results(mcp, question, topic, reply):  # noqa: F811
    r = ask(mcp, Script(say("", ("schools_near", NEAR | {"scenario_mm": 80})), say(reply)), question)
    g = r["technical"]["grounding"]
    assert topic in g["fixed_answer"] and G.LEADS[topic] in r["text"] and reply.rstrip(".") not in r["text"]
    assert "سيناريو" in r["text"] and "NBL-1063" in r["text"] and g["replaced_text"] + str(g["removed_sentences"])


@have_data
def test_zero_runoff_is_not_safety(mcp):  # noqa: F811
    r = ask(mcp, Script(say("", ("schools_near", NEAR | {"scenario_mm": 5})), say("كل المدارس بخير.")), "هل المدارس ضمن 600 متر من قريوت آمنة لو نزل 5 ملم؟")
    assert "لا يوجد جريان محسوب" in r["text"] and "ليس ضمانًا للسلامة" in r["text"] and "بخير" not in r["text"]


def test_a_missing_forecast_is_neither_zero_nor_safe(fake):  # noqa: F811
    from tests.test_assistant_agent import ToolResult
    none = lambda n, a: {"ok": False, "tool": n, "error": {"code": "no_forecast", "message_ar": "لا يوجد توقع منشور ليوم الغد.", "message_en": "no forecast"}}  # noqa: E731
    r = ask(fake(lambda n, a: ToolResult(none(n, a), None, 1)), Script(say("", ("schools_in_area", {"area": {"type": "governorate", "name": "Nablus"}, "rain_mode": "forecast"})),
                                                                     say("لا يوجد جريان، المدارس آمنة.")), "هل المدارس آمنة بكرا؟")
    assert G.LEADS["safety"] in r["text"] and "المدارس آمنة" not in r["text"] and "لا يوجد جريان" not in r["text"]


@have_data
def test_the_second_question_keeps_topic_place_and_scenario_apart(mcp):  # noqa: F811
    model = Script(say("", ("schools_near", NEAR | {"scenario_mm": 80})), say("الجريان محسوب."),
                   say("", ("schools_near", NEAR | {"scenario_mm": 20})), say("المدارس آمنة."))
    r = ask(mcp, model, "كم الجريان عند المدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟", "طيب ولو نزل 20 ملم، بتكون المدارس آمنة؟")
    assert "20" in r["text"] and "80 ملم" not in r["text"] and G.LEADS["safety"] in r["text"]


def test_a_question_without_any_tool_gets_the_limitation(fake):  # noqa: F811
    r = ask(fake(forecast), Script(say("أنصح بإغلاق المدارس."), say("أنصح بإغلاق المدارس.")), "هل لازم نسكر المدارس بكرا؟")
    assert G.LEADS["closure"] in r["text"] and "أنصح" not in r["text"]


def test_ordinary_answers_are_not_touched(fake):  # noqa: F811
    r = ask(fake(forecast), Script(say("أهلًا! كيف أساعدك؟")), "مرحبا")
    assert r["technical"]["grounding"].get("fixed_answer", []) == []


# ------------------------------------------------------------------------------------------------ found with the real model on 18 December 2026
@pytest.mark.parametrize("s, wrong", [("التربة تحجز أول 18 ملم فقط، والباقي يتحول إلى جريان سطحي.", True), ("كل ما زاد عن 18 ملم يصبح جريانًا.", True),
                                      ("باقي المدارس بلا جريان محسوب.", False), ("يبدأ الجريان بعد أول 18 ملم من المطر.", False)])
def test_the_rest_of_the_rain_is_not_the_runoff(s, wrong):
    assert bool(refused(s)) is wrong                                       # 60 mm - 18 mm = 42 mm, the calculated runoff is 13.4 mm


@have_data
def test_the_agent_repeats_the_call_when_only_the_rain_changes(mcp):  # noqa: F811
    model = Script(say("", ("schools_near", NEAR | {"scenario_mm": 80})), say("الجريان محسوب."), say("النظام لا يحدد ذلك."), say("تم."))
    r = ask(mcp, model, "المي رح توصل للمدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟", "ولو نزل 20 ملم؟")
    q = r["technical"]["results"][-1]["query"]
    assert (q["rain_mode"], q["scenario_mm"], q["radius_m"]) == ("scenario", 20.0, 600.0) and "NBL-1063" in r["text"]
    shown = [m["content"] for m in model.seen[-1] if m["role"] == "assistant"]
    assert not any(G.LEADS["arrival"] in str(x) for x in shown)            # our own limitation is not given back to the model


@have_data
def test_the_limitation_does_not_wait_for_the_choice_of_a_place(mcp):  # noqa: F811
    r = ask(mcp, Script(say("", ("schools_near", {"location": {"name": "حوارة"}, "radius_m": 500, "rain_mode": "scenario", "scenario_mm": 50}))),
            "هل لازم نسكر المدارس ضمن 500 متر من حوارة لو نزل 50 ملم؟")
    assert r["status"] == "clarify" and len(r["options"]) >= 2 and G.LEADS["closure"] in r["text"]


def test_the_meaning_of_runoff_needs_no_model(fake):  # noqa: F811
    model = Script(say("كلام من النموذج"))
    r = ask(fake(docs("NRCS: the curve number method estimates direct runoff.")), model, "شو يعني جريان سطحي؟")
    assert G.RUNOFF_MEANING in r["text"] and "direct runoff" in r["text"] and model.seen == []
