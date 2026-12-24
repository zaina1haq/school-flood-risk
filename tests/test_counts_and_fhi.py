"""School counts against their FHI classes, questions without a subject, and the sourced definition of the FHI (final round, 19-20 December)."""
import numpy as np
import pytest

from assistant import compose, documents
from assistant import safeguard as G
from assistant.evidence import Evidence, check_sentence, check_text, collect, counts_asked
from src import config
from tests.test_assistant_agent import Script, ask, have_data, mcp, say  # noqa: F401

BY_CLASS = ("aggregate", {"group_by": "fhi_class"})
COUNTS = {"low": 1, "medium": 33, "high": 100, "very high": 189}
NAMES = {"low": (2, "منخفضة"), "medium": (3, "متوسطة"), "high": (4, "مرتفعة"), "very high": (5, "مرتفعة جدًا")}


def aggregate(counts=None):
    return {"ok": True, "tool": "aggregate", "simple": {"group_by": "fhi_class", "group_by_ar": "فئة القابلية", "scope_ar": "كل المدارس", "n_schools": 323,
            "groups": [{"group": NAMES[c][0], "label_ar": NAMES[c][1], "n_schools": n} for c, n in (counts or COUNTS).items()]}}


@pytest.fixture
def ev():
    e = Evidence()
    collect(e, aggregate())
    return e


# ------------------------------------------------------------------------------------------------ counts
@pytest.mark.parametrize("s, ok", [
    ("لا توجد مدارس في الفئة المنخفضة جدًا.", True), ("منخفضة جدًا: 0 مدرسة.", True), ("لا توجد سوى مدرسة واحدة في الفئة المنخفضة.", True),
    ("189 مدرسة قابليتها مرتفعة جدًا.", True), ("مرتفعة جدًا: لا توجد مدارس", False), ("لا يوجد في الفئة المرتفعة أي مدرسة.", False),
    ("لا توجد أي مدرسة قابليتها متوسطة.", False), ("عدد المدارس في الفئة المرتفعة جدًا صفر مدارس.", False), ("0 مدرسة في الفئة المرتفعة.", False),
    ("لا توجد مدارس في محافظة نابلس.", False), ("189 مدرسة قابليتها منخفضة جدًا.", False), ("33 مدرسة قابليتها مرتفعة.", False)])
def test_a_count_and_a_zero_belong_to_their_class(ev, s, ok):
    assert (check_sentence(s, ev) == []) is ok, check_sentence(s, ev)


def test_no_schools_with_runoff_is_compared_with_the_status():
    e = Evidence(groups=[{"total": 5, "by_fhi_class": {}, "by_runoff_status": {"runoff_at_school": 3, "no_modelled_runoff": 2}}])
    assert check_sentence("لا توجد مدارس عندها جريان محسوب.", e)
    assert check_sentence("لا توجد مدارس عندها جريان محسوب.", Evidence(groups=[{"total": 5, "by_fhi_class": {}, "by_runoff_status": {"no_modelled_runoff": 5}}])) == []


LISTS = {
    "shifted": "- منخفضة جدًا: 189 مدرسة\n- منخفضة: 1 مدرسة\n- متوسطة: 33 مدرسة\n- مرتفعة: 100 مدرسة\n- مرتفعة جدًا: لا توجد مدارس",
    "one wrong": "- منخفضة: 1 مدرسة\n- متوسطة: 100 مدرسة\n- مرتفعة: 100 مدرسة\n- مرتفعة جدًا: 189 مدرسة",
    "one missing": "- منخفضة: 1 مدرسة\n- متوسطة: 33 مدرسة\n- مرتفعة: 100 مدرسة"}


@pytest.mark.parametrize("name", LISTS)
def test_a_wrong_or_incomplete_list_of_classes_is_not_shown_in_part(ev, name):
    kept, removed = check_text("عدد المدارس 323.\n\nتوزيعها حسب الفئة:\n" + LISTS[name], ev)
    assert kept == "عدد المدارس 323." and removed


def test_a_right_list_stays(ev):
    text = "- منخفضة جدًا: 0 مدرسة\n- منخفضة: 1 مدرسة\n- متوسطة: 33 مدرسة\n- مرتفعة: 100 مدرسة\n- مرتفعة جدًا: 189 مدرسة"
    assert check_text(text, ev) == (text, [])
    assert check_text(text.split("\n", 1)[1], ev)[1] == []                  # the empty class may be left out


def test_the_empty_class_is_given_to_the_model_and_to_the_user():
    text = compose.for_model(aggregate())
    assert '"classes_without_any_school": ["منخفضة جدًا"]' in text and '"group":' not in text
    assert "- منخفضة جدًا: 0 مدرسة" in compose.headline(aggregate())
    assert "0 مدرسة" not in " ".join(compose.headline(aggregate(COUNTS | {"low": 1}) | {"tool": "search_places"}))


@pytest.mark.parametrize("q, kept, want", [
    ("كم مدرسة قابليتها منخفضة جدا؟", "مدرسة واحدة فقط لها قابلية منخفضة.", [("very low", 0, 323)]),
    ("How many schools are in the very low class?", "مدرسة واحدة فقط لها قابلية منخفضة.", [("very low", 0, 323)]),
    ("ما عدد المدارس ذات القابلية المتوسطة؟", "النتيجة في الجدول.", [("medium", 33, 323)]),
    ("كم مدرسة قابليتها مرتفعة جدا؟", "189 مدرسة قابليتها مرتفعة جدًا.", []), ("كم عدد المدارس؟", "323 مدرسة.", []),
    ("How many high schools are there?", "323 مدرسة.", []), ("كم مساحة الفئة المرتفعة؟", "", [])])
def test_the_class_that_was_asked_for_is_answered(ev, q, kept, want):
    assert counts_asked(q, kept, ev) == want


@have_data
@pytest.mark.parametrize("q", ["كم مدرسة في كل فئة قابلية؟", "وزّع مدارس نابلس حسب فئات القابلية", "How many schools are in each susceptibility class?"])
def test_the_whole_answer_has_one_count_per_class(mcp, q):  # noqa: F811
    r = ask(mcp, Script(say("", BY_CLASS), say("عدد المدارس 323.\n\n" + LISTS["shifted"])), q)
    assert "لا توجد مدارس" not in r["text"] and r["text"].count("189") == 1 and "مرتفعة جدًا: 189" in r["text"] and "منخفضة جدًا: 0" in r["text"]


# ------------------------------------------------------------------------------------------------ no subject
@pytest.mark.parametrize("q", ["كم عددها؟", "وكم هم؟", "ما قيمتها؟", "شو وضعها؟", "How many are there?", "How much is it?", "What about them?"])
def test_a_question_without_a_subject_is_asked_back_without_a_result(mcp, q):  # noqa: F811
    model = Script(say("", BY_CLASS), say("323 مدرسة."))
    r = ask(mcp, model, q)
    assert r["status"] == "clarify" and model.seen == [] and r["trace"] == [] and "323" not in r["text"]


@have_data
def test_the_same_words_after_a_result_are_a_follow_up(mcp):  # noqa: F811
    near = ("schools_near", {"location": {"name": "مخيم بلاطة"}, "radius_m": 500, "rain_mode": "none"})
    r = ask(mcp, Script(say("", near), say("توجد 5 مدارس."), say("", near), say("عددها 5 مدارس.")), "اعرض المدارس ضمن 500 متر من مخيم بلاطة", "كم عددها؟")
    assert r["status"] == "ok" and "5" in r["text"]


def test_a_selected_school_is_the_subject(mcp):  # noqa: F811
    model = Script(say("", ("school_profile", {"school": "NBL-1145", "rain_mode": "none"})), say("تم."))
    ask(mcp, model, "ما قيمتها؟", selection={"type": "school", "school_id": "NBL-1145"})
    assert model.seen


@pytest.mark.parametrize("q", ["كم عدد المدارس؟", "مرحبا", "من أنت؟", "ما معنى التعرض؟", "كم مدارسها؟", "What are the data sources?", "هل هي آمنة؟"])
def test_questions_with_a_subject_are_not_asked_back(q):
    assert not G.names_no_subject(q)


# ------------------------------------------------------------------------------------------------ FHI
@pytest.mark.parametrize("q", ["ماذا يعني مؤشر خطر الفيضان؟", "ما هو FHI؟", "شو يعني FHI", "عرّف مؤشر قابلية الفيضان", "ما المقصود بالقابلية للفيضان؟", "كيف يُحسب مؤشر خطر الفيضان؟",
                               "What does the Flood Hazard Index mean?", "What is the FHI?", "Explain the flood susceptibility index in simple words", "How is the FHI calculated?"])
def test_the_meaning_of_the_index_is_the_projects_sourced_text(mcp, q):  # noqa: F811
    model = Script(say("القيم من 1 إلى 9."))
    r = ask(mcp, model, q)
    english = q.isascii()
    assert (G.FHI_MEANING_EN if english else G.FHI_MEANING) in r["text"] and model.seen == []
    assert (G.FHI_MEANING if english else G.FHI_MEANING_EN) not in r["text"]


def test_the_difference_between_the_index_and_runoff_gives_both_meanings(mcp):  # noqa: F811
    r = ask(mcp, Script(), "ما الفرق بين FHI والجريان السطحي؟")
    assert G.FHI_MEANING in r["text"] and G.RUNOFF_MEANING in r["text"]


@pytest.mark.parametrize("q", ["ما مؤشر خطر الفيضان لمدرسة NBL-1024؟", "ما مؤشر خطر الفيضان في حوارة؟", "كم مدرسة FHI مرتفع؟", "هل FHI نسبة احتمال؟", "ماذا تقول الوثائق عن مؤشر خطر الفيضان؟",
                               "What is the FHI of NBL-1024?", "شو يعني جريان؟"])
def test_other_questions_about_the_index_keep_their_way(q):
    assert G.asks_fhi_meaning(q) == (False, False)


@pytest.mark.skipif(not config.FHI_PATH.exists(), reason="project data not on this machine")
def test_the_numbers_of_the_definition_are_those_of_the_raster_and_the_method():
    import rasterio
    with rasterio.open(config.FHI_PATH) as src:
        a = src.read(1, masked=True).compressed()
    low, high = f"{float(a.min()):.2f}", f"{float(a.max()):.2f}"
    for text in (G.FHI_MEANING, G.FHI_MEANING_EN):
        for x in (low, high, *(f"{b:g}" for b in np.asarray(config.FHI_BREAKS))):
            assert x in text, x


def test_the_scoring_scale_is_not_the_range_of_the_index():
    e = Evidence(passages={1: {"passage": "scores were subjectively assigned from 1 to 9 for each one. Theoretically, values which are close to 9 have the highest hazard"}})
    for s in ("القيم تتراوح من 1 إلى 9، حيث تشير القيم القريبة من 9 إلى مخاطر أعلى [1].", "قيمة مؤشر خطر الفيضان بين 1 و 9 [1].", "FHI values range from 1 to 9 [1]."):
        assert any("scores of the factors" in x for x in check_sentence(s, e)), s
    assert check_sentence("يأخذ كل عامل درجة من 1 إلى 9 [1].", e) == []


@pytest.mark.parametrize("s", ["يُحسب المؤشر بطريقة التراكب المرجّح للعوامل.", "المؤشر هو المتوسط المرجح للعوامل التسعة.", "تُجمع العوامل بالتراكب المرجحي (WOSP)."])
def test_weighted_is_not_likely(s):
    assert G.unsupported(s) == []


@pytest.mark.parametrize("s", ["من المرجح حدوث فيضان.", "مرجح أن تغرق المدرسة.", "الفيضان مرجح هنا.", "من المرجح أن يصل الماء إلى المدرسة.", "التراكب المرجح يبين أن المدرسة ستغرق."])
def test_likely_stays_a_refused_claim(s):
    assert G.unsupported(s)


def test_the_definition_is_not_repeated_to_the_model(mcp):  # noqa: F811
    model = Script(say("", BY_CLASS), say("تم."))
    ask(mcp, model, "ما هو FHI؟", "كم مدرسة في كل فئة؟")
    assert not any("المعدل السنوي للأمطار" in str(m["content"]) for m in model.seen[0] if m["role"] == "assistant")
    assert documents.question_terms("ما هو FHI؟") is not None
