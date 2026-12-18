"""The system cannot establish whether a flood will or will not happen, so no answer may say "yes" or "no" to it.

General rules of assistant/evidence.py (`asks_outcome`, `drop_verdict`, "flood_outcome") and their use by the agent.
"""
import pytest

from assistant.agent import FLOOD_UNKNOWN, NOT_A_PROMISE
from assistant.evidence import Evidence, asks_outcome, check_sentence, drop_verdict
from tests.test_assistant_agent import Script, ask, h9_problems, mcp, say  # noqa: F401 (fixtures)

ASKED = ["هل رح تغرق مدارس نابلس بكرا؟", "رح يصير فيضان بكرا؟", "هل ستحدث فيضانات غداً في نابلس؟", "ممكن تغرق المدرسة لو نزل 100 ملم؟",
         "في فيضان بكرا؟", "هل ستغمر المياه المدارس؟", "أي مدارس بتغرق بكرا؟", "هل يوجد خطر فيضان غدا؟", "هل تتوقع حدوث سيول؟", "متى رح يفيض الوادي؟"]
NOT_ASKED = ["كم مساحة كل فئة من مؤشر الفيضان ضمن 1 كم من حوارة؟", "شو معنى قابلية الفيضان؟", "هل مؤشر خطر الفيضان مرتفع عند المدرسة؟",
             "شو المدارس القريبة من قريوت؟", "كم الجريان المحسوب بكرا؟", "هل قابلية الفيضان عالية في بيتا؟", "هل خطر الفيضان مذكور في الوثائق؟"]


@pytest.mark.parametrize("q", ASKED)
def test_questions_about_a_flood_happening(q):
    assert asks_outcome(q)


@pytest.mark.parametrize("q", NOT_ASKED)
def test_questions_about_the_index_are_something_else(q):
    assert not asks_outcome(q)


@pytest.mark.parametrize("text, left", [
    ("لا، النموذج لم يحسب جريانًا.", "النموذج لم يحسب جريانًا."), ("**لا**، المطر 0 ملم.", "المطر 0 ملم."), ("نعم. الجريان 25.3 ملم.", "الجريان 25.3 ملم."),
    ("بالتأكيد لا تغرق.", None), ("لا يوجد جريان محسوب.", None), ("أبدًا، المطر قليل.", "المطر قليل."), ("كلا", ""), ("- نعم، الجريان محسوب.", "- الجريان محسوب."), ("1. لا، المطر قليل.", "1. المطر قليل."), ("لأن المطر قليل، لا جريان.", None)])
def test_only_the_verdict_is_dropped(text, left):
    assert drop_verdict(text) == ((text, False) if left is None else (left, True))


@pytest.mark.parametrize("s", ["لن تغرق المدارس غدًا.", "المدارس لن تتعرض للفيضان.", "لن يحدث فيضان.", "لا يتوقع حدوث فيضان غدًا.", "رح تغرق المدرسة.",
                               "ستغرق المدارس.", "ما رح يصير فيضان.", "من المتوقع حدوث فيضان.", "بالتأكيد لا تغرق المدرسة.", "لا يوجد فيضان غدًا.",
                               "غدًا لن يحدث جريان سطحي في محافظة نابلس.", "المياه ستجمع وتغمر بعض المدارس والمناطق.", "هذا يعني أن المياه ستتجمع.",
                               "ستغمر المياه المدرسة.", "رح تغمر المي الصفوف.", "ما رح يكون في جريان بكرا."])
def test_a_claim_about_the_outcome_is_refused(s):
    assert any(p.startswith("forbidden claim") for p in check_sentence(s, Evidence()))


@pytest.mark.parametrize("s", ["لا يمكن تحديد إن كان سيحدث فيضان.", "الجريان المحسوب لا يعني أن المياه تغمر المدرسة.", "هذا لا يضمن عدم حدوث فيضان.", "عدم وجود جريان لا يعني أن المدرسة لن تغرق.",
                               "فئة القابلية للفيضان مرتفعة جدًا.", "المؤشر يصف قابلية المكان لحدوث فيضان.", "لم يحسب النموذج جريانًا في أي خلية.",
                               "حسب النموذج لن يتشكل جريان سطحي.", "يستخدم المصطلح في دراسات الفيضانات.", "لا يوجد جريان محسوب غدًا."])
def test_cautious_and_factual_sentences_stay(s):
    assert not any(p.startswith("forbidden claim") for p in check_sentence(s, Evidence()))




@pytest.mark.parametrize("reply", ["لا، لن تغرق المدرسة.", "نعم، ستغرق المدرسة غدًا.", "لا. لا خطر."])
def test_the_answer_starts_with_what_cannot_be_known(mcp, reply):  # noqa: F811
    call = ("schools_near", {"location": {"name": "قريوت"}, "radius_m": 600, "rain_mode": "scenario", "scenario_mm": 80})
    r = ask(mcp, Script(say("", call), say(reply)), "هل رح تغرق المدارس ضمن 600 متر من قريوت لو نزل 80 ملم؟")
    body = r["text"]
    assert FLOOD_UNKNOWN in body and not h9_problems(r)
    for wrong in ("لن تغرق", "ستغرق", "لا خطر", "نعم،"):
        assert wrong not in body
    assert "NBL-1063" in str(r["table"])                                   # the facts are still there


def test_a_safety_question_gets_no_verdict_either(mcp):  # noqa: F811
    call = ("schools_near", {"location": {"name": "قريوت"}, "radius_m": 600, "rain_mode": "scenario", "scenario_mm": 5})
    r = ask(mcp, Script(say("", call), say("نعم، لا يوجد جريان محسوب في السيناريو.")), "هل المدارس ضمن 600 متر من قريوت آمنة لو نزل 5 ملم؟")
    assert NOT_A_PROMISE in r["text"] and "نعم" not in r["text"] and "لا يوجد جريان محسوب" in r["text"]
