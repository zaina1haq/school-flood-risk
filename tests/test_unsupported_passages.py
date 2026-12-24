"""A retrieved passage that does not say something must not end up behind a confident statement.

The language model is scripted here: each test gives it the wrong verdict a small model really gave, or lets its check fail."""
import json

import pytest

from assistant import agent as agent_module, documents, verify
from assistant.llm import ModelTimeout
from tests.test_assistant_agent import SEARCH, TEXT, Script, ask, docs, fake, mcp, say  # noqa: F401

CN_AR = "رقم المنحنى الأعلى يعني جريانًا أكبر [1]."
ROWS = ("| Analysis | Status | | --- | --- | | I2. Neighbourhood | Mean runoff within 250 m of the school | **Approved** | "
        "| I3. Upslope contribution | Runoff generated upslope that drains through the school's cell | **Not implemented (T15)**: future work | "
        "| Combined score | **Not adopted**: FHI and runoff stay side by side |")


class Model:
    """Accepts every statement with the given words; `says` are the answers of the second look, one list per request."""
    def __init__(self, evidence, *says):
        self.evidence, self.says, self.proofs = evidence, list(says), []

    def structured(self, messages, schema):
        body = messages[-1]["content"]
        if "proofs" in schema["properties"]:
            self.proofs.append(body)
            r = self.says.pop(0)
            if isinstance(r, Exception):
                raise r
            return json.dumps({"proofs": [{"n": i, "says": v} for i, v in enumerate(r, 1)]})
        n = len([x for x in body.split("STATEMENTS:\n")[1].splitlines() if x.strip()])
        return json.dumps({"checks": [{"n": i, "evidence": self.evidence, "verdict": "supported"} for i in range(1, n + 1)]})


def check(model, text, passage, documents_only=False):
    return verify.check_claims(model, text, {1: {"passage": passage}}, [], documents_only)


# ---------------------------------------------------------------------------------------------- the quoted words must say it
def test_words_about_the_same_topic_are_not_proof():
    p = "Empirical models are based on observed input and output data (e.g. rainfall, runoff). They need no soil data."
    kept, checks, removed = check(Model("based on observed input and output data", ["no"], ["no"]), "الجريان السطحي هو الماء الذي لا تمتصه التربة [1].", p)
    assert kept == "" and checks[0]["verdict"] == "not_stated" and checks[0]["by"] == "proof" and len(removed) == 1


def test_a_refusal_counts_only_when_the_statement_alone_gets_it_again():
    two = CN_AR + " رقم المنحنى الأعلى يعني احتمال جريان أكبر [1]."
    m = Model("higher runoff potential", ["yes", "no"], ["yes"])
    kept, _, removed = check(m, two, "Something else stands here. " + TEXT + ".")
    assert not removed and "احتمال" in kept and len(m.proofs) == 2 and m.proofs[1].count("STATEMENT: ") == 1
    assert "Something else" in m.proofs[0] and "Something else" not in m.proofs[1]                        # the second time the sentence alone
    kept, _, removed = check(Model("higher runoff potential", ["yes", "no"], ["no"]), two, TEXT + ".")
    assert len(removed) == 1 and "احتمال" not in kept and "أكبر" in kept


def test_a_partly_supported_summary_is_kept():
    kept, _, removed = check(Model("higher runoff potential", ["partly"]), CN_AR, TEXT + ".")
    assert kept == CN_AR and not removed


def test_the_second_look_sees_the_quoted_sentence_and_not_the_whole_passage():
    far = " ".join(f"Sentence number {i} speaks about something else entirely." for i in range(60))
    m = Model("higher runoff potential", ["yes"])
    check(m, CN_AR, f"{far} {TEXT}. {far}")
    source = m.proofs[0].split("SOURCE: ")[1].split("\nSTATEMENT")[0]
    assert TEXT in source and len(source) <= 900


def test_a_very_long_sentence_is_cut_around_the_quote():
    long = "word " * 600 + "a higher runoff potential follows " + "word " * 600
    assert "higher runoff potential" in verify._around("higher runoff potential", long) and len(verify._around("higher runoff potential", long)) <= 900


# ---------------------------------------------------------------------------------------------- planned is not done
def test_a_line_marked_not_implemented_proves_nothing_about_the_method():
    quote = "Runoff generated upslope that drains through the school's cell"
    kept, checks, _ = check(Model(quote), "الجريان المحسوب هو المياه القادمة من أعلى المنحدر عبر خلية المدرسة [1].", ROWS)
    assert kept == "" and checks[0]["verdict"] == "contradicted" and "Not implemented" in checks[0]["quote"]


@pytest.mark.parametrize("statement, quote", [
    ("مساهمة أعلى المنحدر غير محسوبة في المشروع حاليًا [1].", "Runoff generated upslope that drains through the school's cell"),      # says so itself
    ("المشروع يحسب متوسط الجريان ضمن 250 مترًا من المدرسة [1].", "Mean runoff within 250 m of the school"),                             # another row
    ("يُعرض المؤشر والجريان جنبًا إلى جنب [1].", "FHI and runoff stay side by side")])                                                # stands after the mark
def test_the_mark_belongs_to_its_own_row(statement, quote):
    kept, _, removed = check(Model(quote, ["yes"]), statement, ROWS)
    assert kept == statement and not removed


# ---------------------------------------------------------------------------------------------- equations
GARBLED = "An empirical relationship between I a and S was expressed as ISa = 02. The consistency ratio is CR = [CI/RI] and CR was found to be 0.052."


@pytest.mark.parametrize("equation", ["Ia × S = 0.2", "Ia = 0.2 × S", "Q = P − S", "CR = RI/CI"])
def test_an_equation_that_no_source_has_is_removed(equation):
    kept, checks, removed = check(Model("expressed as ISa = 02", ["yes"]), f"العلاقة بين الفاقد الأولي وسعة الاحتفاظ هي {equation} [1].", GARBLED)
    assert kept == "" and checks[0]["by"] == "formula" and "no source has the equation" in removed[0]["problems"][0]


@pytest.mark.parametrize("statement, passage", [
    ("تُحسب نسبة الاتساق بالمعادلة CR = CI/RI [1].", GARBLED), ("كانت نسبة الاتساق في الدراسة CR = 0.052 [1].", GARBLED),
    ("الفاقد الأولي في المشروع هو Ia = 0.2 × S [1].", "The project uses Ia = 0.2 S for every cell. The consistency ratio is another subject.")])
def test_an_equation_of_the_source_and_a_plain_value_stay(statement, passage):
    kept, _, removed = check(Model(passage.split(". ")[-1][:30], ["yes"]), statement, passage)
    assert kept and not removed


def test_one_right_equation_does_not_vouch_for_a_wrong_one():
    p = "Q = (P - Ia)2 / (P - Ia) + S is the runoff equation. The project uses Ia = 0.2S for every cell."
    kept, _, removed = check(Model("the runoff equation", ["yes"]), "الجريان هو Q = (P - Ia)² / (P + Ia) حيث Ia = 0.2S [1].", p)
    assert kept == "" and "(P + Ia)" in removed[0]["problems"][0]


# ---------------------------------------------------------------------------------------------- a check that fails
class NoCheck(Script):
    def structured(self, messages, schema):
        if "checks" in schema["properties"]:
            raise ModelTimeout("slow")
        return super().structured(messages, schema)


class NoProof(Script):
    def structured(self, messages, schema):
        if "proofs" in schema["properties"]:
            raise ModelTimeout("slow")
        return super().structured(messages, schema)


@pytest.mark.parametrize("model", [NoCheck, NoProof])
def test_an_unchecked_answer_is_not_shown_as_an_answer(fake, model):  # noqa: F811
    m = model(say("", SEARCH), say(CN_AR))
    r = ask(fake(docs(TEXT)), m, "شو يعني رقم المنحنى؟")
    g = r["technical"]["grounding"]
    assert "جريانًا أكبر" not in r["text"] and "لم أتمكن من صياغة إجابة موثّقة" in r["text"] and TEXT in r["text"]
    assert g["fallback"] == "quotes_added" and g["removed_sentences"][0]["problems"] == ["document check: not_checked"]
    assert any(c.get("error") for c in g["document_claims"]) and len(m.seen) == 2                     # and no useless second answer


def test_a_failed_check_keeps_what_was_decided_before_it():
    half = "رقم المنحنى الأعلى يعني جريانًا أكبر [1]."
    kept, checks, removed = check(Model("higher runoff potential", ModelTimeout("slow")), half, TEXT + ".")
    assert kept == "" and checks == [{"error": "proof check failed: ModelTimeout"}] and len(removed) == 1


# ---------------------------------------------------------------------------------------------- is it what was asked?
@pytest.mark.parametrize("gives", ["no", "partly", "unknown"])
def test_true_sentences_that_do_not_answer_the_question_carry_a_warning(fake, gives):  # noqa: F811
    r = ask(fake(docs(TEXT)), Script(say("", SEARCH), say(CN_AR), gives=gives), "كم قسط التأمين ضد الفيضان للمدرسة؟")
    assert r["text"].startswith(agent_module.NOT_THE_ANSWER[gives]) and r["technical"]["grounding"]["answers_question"] == gives


def test_a_failed_question_check_is_not_taken_for_a_yes():
    class Broken:
        def structured(self, messages, schema):
            raise ModelTimeout("slow")
    assert verify.answers_question(Broken(), "؟", CN_AR) == "unknown" == verify.answers_question(object(), "؟", CN_AR)


def test_a_direct_answer_carries_no_warning(fake):  # noqa: F811
    r = ask(fake(docs(TEXT)), Script(say("", SEARCH), say(CN_AR)), "شو يعني رقم المنحنى؟")
    assert not any(x in r["text"] for x in agent_module.NOT_THE_ANSWER.values()) and "أكبر" in r["text"]


def test_documents_that_do_not_cover_it_need_no_second_warning(fake):  # noqa: F811
    m = Script(say("", SEARCH), say("لا توجد معلومات في الوثائق عن قسط التأمين."), gives="no")
    r = ask(fake(docs(TEXT)), m, "كم قسط التأمين ضد الفيضان للمدرسة؟")
    assert r["text"].startswith("لا توجد معلومات") and not any(x in r["text"] for x in agent_module.NOT_THE_ANSWER.values())


# ---------------------------------------------------------------------------------------------- a question that asks for an equation
def test_a_readable_equation_stays_among_the_passages():
    clean, garbled = "The method is Q = (P − 0.2S)2 (P + 0.8S) for P > 0.2S.", "CN S= + 1000 10 [10–12] for potential maximum retention"
    assert documents.has_equation(clean) and not documents.has_equation(garbled) and not documents.has_equation("CR was 0.052 (n = 9)")
    many = [(f"g#{i}", f"{garbled} {i}") for i in range(8)] + [("c#1", clean)]
    payload = {"ok": True, "simple": {"passages": [{"cite": "x", "passage": t} for _, t in many]}, "technical": {"passages": [{"chunk_id": c} for c, _ in many]}}
    ids = lambda eq: [p["chunk_id"] for p in documents.fuse([payload], equation=eq)[0]]  # noqa: E731
    assert "c#1" in ids(True) and len(ids(True)) == 5 and "c#1" not in ids(False)


@pytest.mark.parametrize("q, yes", [("شو معادلة الجريان؟", True), ("ما هي المعادلات المستخدمة؟", True), ("What is the runoff equation?", True),
                                    ("شو معدل الجريان؟", False), ("شو يعني الجريان السطحي؟", False)])
def test_questions_that_ask_for_an_equation(q, yes):
    assert documents.asks_equation(q) is yes


def test_brackets_come_from_the_source_that_kept_them():
    lost, whole = "Q = P - 0.2S 2 P + 0.8S Curves on this sheet", "Q = (P − 0.2S)2 (P + 0.8S) for P > 0.2S"
    both = {1: {"passage": lost}, 2: {"passage": whole}}
    right = "معادلة الجريان هي Q = (P − 0.2S)² / (P + 0.8S)"
    assert verify.formula_source(right, both) == 2
    kept, _, removed = verify.check_claims(Model("Q = (P − 0.2S)2", ["yes"]), right + " [1].", both, [])
    assert "/ (P + 0.8S)" in kept and not removed
    kept, _, _ = verify.check_claims(Model("Q = (P − 0.2S)2", ["yes"]), "معادلة الجريان هي Q = (P − 0.2S)² / P + 0.8S [1].", both, [])
    assert "P + 0.8S" not in kept                                              # the source has the brackets, the statement lost them


# ---------------------------------------------------------------------------------------------- initial abstraction: Ia = 0.2 S
HANDBOOK = ("Thus, I a was assumed to be a function of the maximum potential retention, S. An empirical relationship between I a and S was expressed as ISa = 02. "
            "[10–10] Figure 10–1 illustrates the variability for this relationship. Curves on this sheet are for the case Ia=0.2S, so that the curve number follows.")


@pytest.mark.parametrize("equation", ["ISa = 0.2", "ISa = 02", "Ia = 0.2", "IaS = 0.2", "Ia = 0.3"])
def test_a_value_without_its_factor_or_with_a_garbled_symbol_is_removed(equation):
    kept, checks, removed = check(Model("Curves on this sheet are for the case", ["yes"]), f"العلاقة التجريبية هي {equation} في الدليل الأمريكي [1].", documents.usable_text(HANDBOOK), True)
    assert kept == "" and checks[0]["by"] == "formula" and "no source has the equation" in removed[0]["problems"][0]


@pytest.mark.parametrize("equation", ["Ia = 0.2 S", "Ia = 0.2S", "Ia = 0.2 من S", "Ia = 0.2 من قيمة S"])
def test_the_right_relationship_stays(equation):
    kept, _, removed = check(Model("Curves on this sheet are for the case", ["yes"]), f"العلاقة التجريبية هي {equation} في الدليل الأمريكي [1].", documents.usable_text(HANDBOOK), True)
    assert equation in kept and not removed


def test_an_equation_that_lost_its_decimal_point_is_not_shown_to_the_model():
    text = documents.usable_text(HANDBOOK)
    assert "ISa" not in text and documents.DAMAGED in text and "Ia=0.2S" in text and "expressed as" in text
    assert documents.usable_text("CR = 0.052 and n = 10, S = 0 here") == "CR = 0.052 and n = 10, S = 0 here"


def test_a_value_of_the_project_data_in_a_mixed_answer_is_left_to_the_number_check():
    passages = {1: {"passage": "Curves on this sheet are for the case Ia=0.2S."}}
    assert verify.wrong_value("مؤشر المدرسة FHI = 4.21", passages, documents_only=False) is None
    assert verify.wrong_value("الفاقد الأولي Ia = 12.3 mm", passages, documents_only=False) is None
    assert verify.wrong_value("الفاقد الأولي Ia = 0.2", passages, documents_only=False) == "Ia = 0.2"


# ---------------------------------------------------------------------------------------------- which runoff is negligible?
KINDS = ("Four types of runoff are distinguished here. Channel runoff occurs when rain falls on a flowing stream. It appears in the hydrograph at the start of the storm. "
         "This type of runoff is generally a negligible quantity in flood hydrographs and is ignored except in special studies. "
         "Surface runoff or overland flow occurs when the rainfall rate is greater than the infiltration rate. The runoff equation was developed for this condition.")
NEGLIGIBLE = "This type of runoff is generally a negligible quantity"


@pytest.mark.parametrize("statement", ["الجريان السطحي عادةً مهمل في هيدروغراف الفيضان [1].", "الجريان مهمل بشكل عام أثناء الفيضانات [1].",
                                       "الجريان السطحي في القنوات كميته مهملة في الفيضانات [1]."])
def test_what_is_said_of_rain_on_the_stream_is_not_said_of_surface_runoff(statement):
    kept, checks, removed = check(Model(NEGLIGIBLE, ["yes"]), statement, KINDS)
    assert kept == "" and checks[0]["verdict"] == "contradicted" and "Channel runoff" in removed[0]["source_says"]


@pytest.mark.parametrize("quote, statement", [
    (NEGLIGIBLE, "جريان المجرى الناتج عن سقوط المطر مباشرة على المجرى المائي كميته مهملة عادة [1]."),
    ("Surface runoff or overland flow occurs when", "يحدث الجريان السطحي عندما تتجاوز شدة المطر معدل الترشيح [1].")])
def test_the_kind_that_the_source_speaks_about_is_kept(quote, statement):
    kept, _, removed = check(Model(quote, ["yes"]), statement, KINDS)
    assert kept == statement and not removed


def test_this_type_is_never_shown_or_judged_without_the_sentence_that_names_it():
    long = KINDS + " " + " ".join(f"Table {i} gives other values of the gauge." for i in range(60))
    cut = documents.snippet(long, ["negligible quantity flood hydrographs"], 420)
    assert "negligible" in cut and "Channel runoff occurs" in cut
    m = Model(NEGLIGIBLE, ["no"], ["no"])
    check(m, "جريان المجرى كميته مهملة عادة [1].", KINDS)
    assert all("Channel runoff occurs" in p for p in m.proofs) and len(m.proofs) == 2


# ---------------------------------------------------------------------------------------------- exposure
UN = "Exposure People, property, systems, or other elements present in hazard zones that are thereby subject to potential losses."


def test_a_question_about_a_meaning_also_searches_the_bare_term():
    assert documents.term_queries("شو يعني التعرض للفيضان؟") == ["exposure definition", "exposure"]
    assert documents.term_queries("كيف نقلل الهشاشة؟") == ["vulnerability"] and documents.term_queries("مرحبا") == []


def test_exposure_needs_a_source_that_names_it():
    said = "التعرض يُحسب عندما ينزل المطر على المدرسة [1]."
    kept, _, removed = check(Model("is computed from the rainfall", ["yes"]), said, "Runoff Q is computed from the rainfall R and the retention S.")
    assert kept == "" and removed
    right = "التعرض هو وجود الناس والممتلكات في مناطق الخطر [1]."
    assert check(Model("present in hazard zones", ["yes"]), right, UN)[0] == right
    advice = "عند التعرض للفيضان تُخلى المدرسة إلى مكان مرتفع [1]."                # the ordinary word, not the term
    assert check(Model("evacuate to higher ground", ["yes"]), advice, "During a flood, evacuate to higher ground.")[0] == advice


def test_the_instructions_keep_the_six_terms_apart():
    from assistant.prompt import SYSTEM
    assert "flood\nexposure" not in SYSTEM and all(w in SYSTEM for w in ("susceptibility (", "exposure (", "vulnerability (", "actual inundation (", "flood risk ("))


def test_another_term_in_brackets_is_taken_out():
    from assistant.evidence import Evidence, fix_wording
    assert fix_wording("التعرض (FHI) يصف العناصر.", Evidence()) == "التعرض يصف العناصر."
    assert fix_wording("التعرض (exposure) والقابلية للفيضان (FHI).", Evidence()) == "التعرض (exposure) والقابلية للفيضان (FHI)."


def test_exposure_explained_in_the_middle_of_a_sentence_needs_its_source_too():
    said = "لا، هما مختلفان: التعرض يعني وجود السكان في منطقة قد تغمرها المياه [1]."
    assert check(Model("stay separate indicators", ["yes"]), said, "FHI and runoff stay separate indicators for every school.")[0] == ""


@pytest.mark.parametrize("question, text, yes", [
    ("شو يعني التعرض للفيضان؟", "التعرض هو وجود أشخاص أو ممتلكات في مناطق الخطر [3].", True),
    ("ما الفرق بين التعرض والهشاشة؟", "*   **التعرض (Exposure):** هو وجود الناس في مناطق الخطر [2].", False),        # the second term is missing
    ("كم مدرسة ضمن التعرض؟", "التعرض هو وجود الناس في مناطق الخطر [2].", False),                                  # not a question about a meaning
    ("شو يعني التعرض للفيضان؟", "الهشاشة هي خصائص المجتمع، وهي مستقلة عن التعرض [1].", False)])
def test_a_definition_answers_a_question_about_the_meaning(question, text, yes):
    assert verify.defines(question, text) is yes


# ---------------------------------------------------------------------------------------------- the passage with the equation
def test_a_relation_between_the_symbols_of_the_question_stays_in_the_excerpt():
    long = " ".join(f"The retention and the abstraction of watershed {i} are discussed in another chapter of the book." for i in range(30))
    cut = documents.snippet(long + " The sheet uses the case Ia=0.2S. " + long, ["initial abstraction Ia potential maximum soil retention S"], 500)
    assert "Ia=0.2S" in cut


def test_a_citation_moves_to_the_best_passage_that_has_the_number():
    from assistant.evidence import Evidence, recite
    ev = Evidence()
    ev.passages = {1: {"passage": "The maximum loss is Ia + S."}, 2: {"passage": "the case Ia=0.2S"}, 3: {"passage": "Ia = 0.2 S is used"}}
    assert "[2]" in recite("الفاقد الأولي يساوي 20% من سعة الاحتفاظ أي Ia = 0.2 × S [1].", ev)
    assert "[1]" in recite("الفاقد الأولي يساوي 35% من سعة الاحتفاظ [1].", ev)                                # nobody has it: nothing is moved


def test_what_direct_runoff_consists_of_is_not_said_of_surface_runoff():
    p = "The rainfall-runoff relation gives direct runoff, which consists of channel runoff, surface runoff, and subsurface flow in unknown proportions."
    q = "direct runoff, which consists of channel runoff, surface runoff, and subsurface flow"
    assert check(Model(q, ["yes"]), "الجريان السطحي هو مجموع جريان القنوات والجريان السطحي والجريان تحت السطحي [1].", p)[0] == ""
    right = "الجريان المباشر يتكون من جريان المجرى والجريان السطحي والجريان تحت السطحي [1]."
    assert check(Model(q, ["yes"]), right, p)[0] == right


def test_the_word_exposure_elsewhere_on_the_page_is_not_a_source_for_it():
    p = "The project screens the schools for flood exposure in general terms. " + "The FHI map has five classes. " * 40 + "FHI and runoff stay separate indicators for every school."
    said = "لا، هما مختلفان: التعرض يعني وجود السكان في منطقة قد تغمرها المياه [1]."
    assert check(Model("FHI and runoff stay separate indicators", ["yes"]), said, p)[0] == ""
