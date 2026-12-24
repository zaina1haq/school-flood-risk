"""Unit tests of the assistant: parsing, guard, evidence, documents, claim check, settings, model adapter.

No language model and no data are needed here. The agent as a whole is tested in test_assistant_agent.py.
"""
import asyncio
import json
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from zoneinfo import ZoneInfo

import pytest

from assistant import arabic, compose, documents, llm, settings, state, verify
from assistant.evidence import Evidence, check_sentence, check_text, collect, fix_school_names, tidy
from assistant.guard import Guard, Turn

TODAY = date(2026, 12, 16)


# ------------------------------------------------------------------------------------------------ what the user said
@pytest.mark.parametrize("text, metres", [
    ("ضمن 800 متر", {800}), ("ضمن ٨٠٠ م", {800}), ("نص كيلو", {500}), ("ضمن كيلو", {1000}), ("كيلو ونص", {1500}),
    ("1.5 كم", {1500}), ("1,200 m", {1200}), ("خمسمية متر", {500}), ("لو نزل 80 ملم", set()), ("80 mm within 2 km", {2000})])
def test_distances(text, metres):
    assert arabic.read(text, TODAY).distances_m == metres


@pytest.mark.parametrize("text, mm", [("لو نزل 80 ملم", {80}), ("٨٠ مم", {80}), ("ثمانين ملم", {80}), ("80 متر", set()), ("80 mm", {80})])
def test_rain(text, mm):
    assert arabic.read(text, TODAY).rain_mm == mm


@pytest.mark.parametrize("text, day", [
    ("بكرا", "2026-12-17"), ("غدًا", "2026-12-17"), ("بعد بكرا", "2026-12-18"), ("اليوم", "2026-12-16"), ("مبارح", "2026-12-15"),
    ("يوم 2026-12-12", "2026-12-12"), ("12 ديسمبر", "2026-12-12"), ("12 كانون الأول 2026", "2026-12-12"), ("12/12/2026", "2026-12-12")])
def test_dates(text, day):
    assert {d.isoformat() for d in arabic.read(text, TODAY).dates} == {day}


def test_school_ids_are_not_numbers():
    v = arabic.read("شو وضع NBL-1145؟", TODAY)
    assert v.school_ids == {"NBL-1145"} and not v.bare


# ------------------------------------------------------------------------------------------------ guard
@pytest.fixture(scope="module")
def guard():
    from mcp import Client
    from mcp_server.server import server

    async def listed():
        async with Client(server) as c:
            return (await c.list_tools()).tools
    return Guard(asyncio.run(listed()))


def turn(question, ctx=None, selection=None):
    c = state.new_context()
    c.update(ctx or {})
    return Turn(question, arabic.read(question, TODAY), c, selection, TODAY)


def test_thirteen_tools_and_hidden_arguments(guard):
    assert len(guard.schemas) == 13
    assert all("run_id" not in s["properties"] for s in guard.schemas.values())
    assert "query_en" in guard.schemas["search_documents"]["properties"]


@pytest.mark.parametrize("name, args, hint", [
    ("schools_near", {"location": {"name": "بيتا"}, "distance_m": 500}, "distance_m"),
    ("schools_near", {"location": {"nam": "بيتا"}, "radius_m": 500}, "did you mean 'name'"),
    ("runoff_scenario", {"area": {"type": "circle", "name": "بيتا"}}, "area.type"),
    ("schools_near", {"radius_m": 500}, "location"),
    ("aggregate", {"group_by": "colour"}, "group_by"),
    ("school_profil", {"school": "NBL-1145"}, "school_profile")])
def test_wrong_calls_are_rejected_with_a_reason(guard, name, args, hint):
    d = guard.check(name, args, turn("المدارس حول بيتا ضمن 500 متر"))
    assert d.action == "reject" and hint in d.message


@pytest.mark.parametrize("args", ["not json", ["a"], 5])
def test_arguments_must_be_an_object(guard, args):
    assert guard.check("list_layers", args, turn("ما الطبقات؟")).action == "reject"


def test_repairs_are_recorded(guard):
    d = guard.check("schools_near", {"location": {"name": "بيتا", "radius_m": "٥٠٠"}}, turn("المدارس حول بيتا ضمن 500 متر"))
    assert d.action == "call" and d.args["radius_m"] == 500 and len(d.repairs) == 2


def test_invented_distance_is_removed_and_given_distance_wins(guard):
    d = guard.check("schools_near", {"location": {"name": "بيتا"}, "radius_m": 500}, turn("المدارس القريبة من بيتا"))
    assert d.action == "call" and "radius_m" not in d.args                          # the server then asks for a distance
    d = guard.check("schools_near", {"location": {"name": "بيتا"}, "radius_m": 500}, turn("المدارس القريبة من بيتا ضمن 2 كم"))
    assert d.args["radius_m"] == 2000


@pytest.mark.parametrize("args, reason", [
    ({"location": {"lat": 32.1, "lon": 35.2}, "radius_m": 500}, "invented_coordinates"),
    ({"location": {"place_id": "gn:999999"}, "radius_m": 500}, "invented_id"),
    ({"location": {"name": "حوارة"}, "radius_m": 500}, "name_not_from_user")])
def test_places_must_come_from_the_user_or_a_result(guard, args, reason):
    d = guard.check("schools_near", args, turn("المدارس حول بيتا ضمن 500 متر"))
    assert (d.action, d.reason) == ("reject", reason)


def test_an_english_name_is_not_rewritten_in_arabic(guard):
    d = guard.check("schools_near", {"location": {"name": "أقربا"}, "radius_m": 1000}, turn("Which schools are within 1 km of Aqraba?"))
    assert d.action == "reject" and '{"name": "Aqraba"}' in d.message


def test_the_model_may_not_choose_between_places_with_one_name(guard):
    t = turn("المدارس قرب بلاطة ضمن 500 متر")
    t.seen_ids, t.unconfirmed = {"gn:1", "pcbs:2"}, [{"place_id": "gn:1"}, {"place_id": "pcbs:2"}]
    assert guard.check("schools_near", {"location": {"place_id": "gn:1"}, "radius_m": 500}, t).action == "clarify"


def test_scenario_and_forecast_are_not_mixed(guard):
    call = lambda q, args, ctx=None: guard.check("school_profile", {"school": "NBL-1145", **args}, turn(q, ctx))
    assert call("شو وضع NBL-1145 لو نزل 80 ملم؟", {"rain_mode": "forecast"}).reason == "scenario_mode"
    assert call("شو وضع NBL-1145 لو نزل 80 ملم؟", {"rain_mode": "scenario", "scenario_mm": 50}).args["scenario_mm"] == 80
    assert call("شو وضع NBL-1145 بكرا؟", {"rain_mode": "scenario", "scenario_mm": 50}).reason == "scenario_not_asked"
    assert call("شو وضع NBL-1145 لو نزل مطر كثير؟", {"rain_mode": "scenario", "scenario_mm": 50}).reason == "needs_rain"


def test_a_named_day_after_a_scenario_means_the_forecast_of_that_day(guard):
    ctx = {"rain_mode": "scenario", "scenario_mm": 80}
    area = {"area": {"type": "name", "name": "محافظة نابلس"}, "rain_mode": "scenario", "scenario_mm": 80}
    for q in ("هل رح تغرق مدارس محافظة نابلس بكرا؟", "وبكرا في محافظة نابلس؟"):
        assert guard.check("runoff_scenario", area, turn(q, ctx)).reason == "scenario_not_asked"
    for q in ("نفس السيناريو لمحافظة نابلس بكرا", "ولو نزل 80 ملم بكرا في محافظة نابلس؟", "ومحافظة نابلس؟"):
        d = guard.check("runoff_scenario", area, turn(q, ctx))
        assert d.action == "call" and d.args["scenario_mm"] == 80, (q, d)


def test_a_follow_up_keeps_the_scenario_until_the_user_changes_it(guard):
    ctx = {"rain_mode": "scenario", "scenario_mm": 60, "places": {"NBL-1145": "x"}}
    keep = guard.check("school_profile", {"school": "NBL-1145"}, turn("طيب والمدرسة NBL-1145؟", ctx))
    assert (keep.args["rain_mode"], keep.args["scenario_mm"]) == ("scenario", 60) and keep.repairs
    for q in ("وبكرا؟", "وحسب التوقع؟"):
        assert guard.check("school_profile", {"school": "NBL-1145"}, turn(q, ctx)).args.get("rain_mode", "forecast") == "forecast"


def test_dates_come_from_the_user(guard):
    call = lambda q, args: guard.check("school_profile", {"school": "NBL-1145", **args}, turn(q))
    assert call("شو وضع NBL-1145 يوم 2026-12-12؟", {}).args["forecast_date"] == "2026-12-12"
    assert "forecast_date" not in call("شو وضع NBL-1145؟", {"forecast_date": "2024-01-01"}).args
    assert "forecast_date" not in call("شو وضع NBL-1145 بكرا؟", {"forecast_date": "2026-12-18"}).args


def test_the_run_is_pinned_until_newer_data_or_another_day_is_asked(guard):
    ctx = {"run_id": "ecmwf_ifs_2026121606_req20261216T1212Z", "run_day": "2026-12-17", "places": {"NBL-1145": "x"}}
    call = lambda q: guard.check("school_profile", {"school": "NBL-1145"}, turn(q, ctx)).args
    assert call("وضع NBL-1145 بكرا")["run_id"] == ctx["run_id"]
    for q in ("حدث التوقع للمدرسة NBL-1145", "وضع NBL-1145 يوم 2026-12-12", "أحدث توقع للمدرسة NBL-1145"):
        assert "run_id" not in call(q)


def test_a_new_local_day_drops_the_run():
    old = {**state.new_context(), "local_day": "2026-12-15", "run_id": "r", "run_day": "2026-12-16", "radius_m": 800}
    new = state.load_context(old, TODAY)
    assert new["run_id"] is None and new["run_day"] is None and new["radius_m"] == 800
    assert state.load_context({"v": 99, "run_id": "r"}, TODAY)["run_id"] is None and state.load_context("x", TODAY)["places"] == {}


def test_map_selection_is_inserted_by_code(guard):
    here = {"name": state.SELECTION}
    point, poly = {"type": "point", "lat": 32.2, "lon": 35.25}, {"type": "polygon", "geometry": {"type": "Polygon", "coordinates": []}}
    q = "المدارس هون ضمن 500 متر"
    assert guard.check("schools_near", {"location": here, "radius_m": 500}, turn(q, None, point)).args["location"] == {"lat": 32.2, "lon": 35.25}
    d = guard.check("schools_near", {"location": {"lat": 31.0, "lon": 35.0}, "radius_m": 500}, turn(q, None, point))
    assert d.args["location"]["lat"] == 32.2 and any("replaced" in r for r in d.repairs)
    assert guard.check("schools_near", {"location": here, "radius_m": 500}, turn(q, None, poly)).reason == "selection_polygon"
    d = guard.check("schools_in_area", {"area": {"type": "name", "name": state.SELECTION}}, turn(q, None, poly))
    assert d.args["area"]["type"] == "polygon" and d.args["area"]["crs"] == "EPSG:4326"
    assert guard.check("schools_near", {"location": here, "radius_m": 500}, turn(q)).reason == "no_selection"


# ------------------------------------------------------------------------------------------------ evidence
def near(by_class, statuses=None, schools=(), mode="forecast", tomorrow=True, day="2026-12-17"):
    n = sum(by_class.values())
    rain = {"mode": mode, "forecast_day": day, "is_tomorrow": tomorrow} if mode == "forecast" else {"mode": "scenario", "rain_mm": 80}
    return {"ok": True, "tool": "schools_near", "query": {"radius_m": 800}, "simple": {
        "rain_source": rain, "schools": list(schools), "group": {"all_results_summary": {
            "n_schools": n, "by_fhi_class": by_class, "by_runoff_status": statuses or {"no_modelled_runoff": n}}, "schools_found": n}}}


def ev_of(*payloads):
    ev = Evidence()
    for p in payloads:
        collect(ev, p)
    return ev


def test_a_number_must_belong_to_its_class():
    ev = ev_of(near({"Very high": 9, "High": 2}))
    assert check_sentence("9 مدارس في فئة القابلية المرتفعة جدًا.", ev) == []
    assert check_sentence("2 مدارس في فئة القابلية المرتفعة جدًا.", ev)
    assert check_sentence("جميع المدارس الـ11 في فئة القابلية المرتفعة جدًا.", ev)
    assert check_sentence("لا يوجد جريان محسوب عند جميع المدارس.", ev) == []
    assert check_sentence("15 مدرسة ضمن 800 متر.", ev)


def test_a_list_under_all_schools_is_checked_as_all_schools():
    kept, removed = check_text("جميع المدارس في هذه المنطقة:\n- القابلية للفيضان: مرتفعة جدًا.", ev_of(near({"Very high": 40, "High": 2})))
    assert removed and "مرتفعة جدًا" not in kept


def profile(mode="scenario", status="runoff_at_school"):
    return {"ok": True, "tool": "school_profile", "query": {"scenario_mm": 80}, "simple": {
        "school_id": "NBL-1145", "name_en": "ibn elhayatham basic for boys",
        "rain_source": {"mode": "scenario", "rain_mm": 80} if mode == "scenario" else {"mode": "forecast", "forecast_day": "2026-12-12", "is_tomorrow": mode == "tomorrow"},
        "part1_static_susceptibility": {"fhi": 6.99, "fhi_class": 5, "class_en": "Very high"},
        "part2_modelled_runoff": {"status": status, "rain_mm": 80, "soil_holds_first_mm": 18, "runoff_mm": 25.289}}}


@pytest.mark.parametrize("sentence, good", [
    ("الجريان المحسوب عند المدرسة 25.3 ملم في سيناريو مطر 80 ملم.", True),
    ("الجريان المحسوب عند المدرسة 80 ملم.", False),                       # the rain given as the runoff
    ("تحتجز التربة أول 18 ملم من المطر.", True),
    ("الجريان المحسوب 25.3 سم.", False),
    ("قابلية الفيضان متوسطة في المدرسة.", False),
    ("المؤشر FHI هو 6.99، أي قابلية مرتفعة جدًا.", True),
    ("المدرسة NBL-1200 فيها جريان 25.3 ملم.", False)])
def test_value_unit_and_subject_must_fit(sentence, good):
    assert (check_sentence(sentence, ev_of(profile())) == []) is good


@pytest.mark.parametrize("sentence", [
    "المدرسة آمنة.", "لا يوجد أي خطر.", "سوف يحدث فيضان.", "احتمال الفيضان 70%.", "عمق المياه 25.3 ملم.", "المدرسة مرتفعة الخطورة.",
    "توقع الغد هو 80 ملم.", "لا يوجد جريان عند المدرسة.", "القابلية مرتفعة جدًا بسبب نوع الصخور."])
def test_forbidden_and_false_statements(sentence):
    assert check_sentence(sentence, ev_of(profile()))


@pytest.mark.parametrize("sentence", ["هذا لا يعني أن المدرسة آمنة.", "هذا سيناريو افتراضي وليس توقعًا.", "القيمة لا تمثل عمق المياه."])
def test_cautious_wording_is_kept(sentence):
    assert check_sentence(sentence, ev_of(profile())) == []


def test_archived_day_is_not_tomorrow_and_dates_must_match():
    ev = ev_of(profile("archived", "no_modelled_runoff"))
    assert check_sentence("غدًا لا يوجد جريان محسوب.", ev)
    assert check_sentence("يوم 12 ديسمبر 2026 لا يوجد جريان محسوب.", ev) == []
    assert check_sentence("يوم 12/12/2026 لا يوجد جريان محسوب.", ev) == []
    assert check_sentence("يوم 13 ديسمبر 2026 لا يوجد جريان محسوب.", ev)
    assert check_sentence("يوجد جريان محسوب عند المدرسة.", ev)


def test_no_information_claim_needs_a_search():
    ev = ev_of(profile())
    assert check_sentence("لا توجد معلومات عن إجراءات السلامة.", ev)
    ev.searched = True
    assert check_sentence("لا توجد معلومات عن إجراءات السلامة.", ev) == []


def test_nearest_farthest_and_range_use_the_full_result():
    rows = [{"school_id": f"NBL-100{i}", "distance_m": d, "modelled_runoff": {"runoff_mm": q, "status": "runoff_at_school"},
             "static_susceptibility": {"fhi_class": 5}} for i, (d, q) in enumerate([(100, 12.3), (400, 20.0), (790, 39.1)])]
    ev = ev_of(near({"Very high": 3}, {"runoff_at_school": 3}, rows, "scenario"))
    assert check_sentence("أبعد مدرسة على مسافة 790 م.", ev) == [] and check_sentence("أبعد مدرسة على مسافة 400 م.", ev)
    assert check_sentence("يتراوح الجريان بين 12.3 ملم و 39.1 ملم.", ev) == [] and check_sentence("يتراوح الجريان بين 12.3 ملم و 20 ملم.", ev)


def test_school_names_are_restored():
    ev = ev_of(profile())
    for wrong in ("مدرسة ابن الهيثم للبنين (NBL-1145)", "NBL-1145 (مدرسة ابن الهيثم)"):
        out = fix_school_names(wrong + " قابليتها مرتفعة جدًا.", ev)
        assert "ibn elhayatham basic for boys" in out and "الهيثم" not in out


def test_tidy_removes_codes_and_empty_headings():
    assert tidy("القابلية مرتفعة جدًا (Very high).\n\n**المصادر:**") == "القابلية مرتفعة جدًا."


# ------------------------------------------------------------------------------------------------ documents and claim check
REFS = "References " + " ".join(f"Surname{c}, A. B., & Other, C. ({y}). A title. Journal, 3, 1-9." for c, y in zip("abcdefgh", range(2001, 2009)))
CN = "The relationship is: Q = (P − 0.2S)2 (P + 0.8S) for P > 0.2S S = 25400 CN − 254 Where P is the daily rainfall (mm)"


def found(*items):
    return {"ok": True, "simple": {"passages": [{"passage": t, "cite": c} for c, t in items]},
            "technical": {"passages": [{"chunk_id": c, "doc_id": c.split("#")[0]} for c, _ in items]}}


def test_fusion_merges_duplicates_and_drops_reference_lists():
    best, report = documents.fuse([found(("a#1", "x y"), ("r#9", REFS)), found(("b#2", "z w"), ("a#1", "x y"))])
    assert [p["chunk_id"] for p in best] == ["a#1", "b#2"] and report["reference_lists_dropped"] == ["r#9"]
    assert documents.fuse([found(("r#9", REFS)), {"ok": False, "error": {"code": "no_results"}}])[0] == []


def test_citations_in_running_text_are_not_a_reference_list():
    assert not documents.is_reference_list("Floods are frequent (Shadeed, 2008; Shadeed & Lange, 2010). " * 6)


@pytest.mark.parametrize("ar, en, ok", [("هل المؤشر لا يمثل العمق؟", "does the index represent depth", False),
                                        ("هل المؤشر لا يمثل العمق؟", "does the index not represent depth", True),
                                        ("مطر 80 ملم", "rainfall", False), ("مطر ٨٠ ملم", "80 mm rainfall", True)])
def test_the_english_query_keeps_numbers_and_negation(ar, en, ok):
    assert (documents.english_query_problem(ar, en) is None) is ok


def test_formulas_are_compared_symbol_by_symbol():
    p = {3: {"passage": CN}}
    assert verify.formula_source("Q = (P − 0.2S)² / (P + 0.8S)", p) == 3 and verify.formula_source("S = 25400/CN − 254", p) == 3
    for wrong in ("Q = (P + 0.2S)² / (P + 0.8S)", "S = 25400/CN + 254", "Q = (P − 0.3S)² / (P + 0.8S)"):
        assert verify.formula_source(wrong, p) is None


def proofs(messages, says="yes"):
    """The second look at the quoted sentence alone: these fake models find that it says what the statement says."""
    return json.dumps({"proofs": [{"n": i, "says": says} for i in range(1, messages[-1]["content"].count("STATEMENT: ") + 1)]})


class Judge:
    """A model whose verdicts are given."""
    def __init__(self, *checks):
        self.checks = checks

    def structured(self, messages, schema):
        if "proofs" in schema["properties"]:
            return proofs(messages)
        return json.dumps({"checks": [{"n": i, "evidence": e, "verdict": v} for i, (v, e) in enumerate(self.checks, 1)]})


def test_claim_check_removes_contradicted_and_unproven_statements():
    p = {1: {"passage": "A higher curve number indicates a higher runoff potential."}}
    text = "رقم المنحنى الأعلى يعني جريانًا أكبر [1]. رقم المنحنى الأعلى يعني جريانًا أقل [1]. المنحنى يقاس كل سنة [1]."
    kept, checks, removed = verify.check_claims(Judge(("supported", "higher runoff potential"), ("contradicted", "higher runoff potential"),
                                                      ("supported", "measured every year in spring")), text, p, [])
    assert kept.startswith("رقم المنحنى الأعلى يعني جريانًا أكبر") and len(removed) == 2
    assert checks[2]["verdict"] == "not_stated"                                # the quoted words are not in the passage


def test_an_uncited_statement_of_a_document_answer_is_checked_and_cited():
    p = {1: {"passage": "A higher curve number indicates a higher runoff potential."}}
    kept, _, removed = verify.check_claims(Judge(("supported", "higher runoff potential")), "رقم المنحنى الأعلى يعني جريانًا أكبر", p, [], True)
    assert kept.endswith("[1]") and not removed
    kept, _, removed = verify.check_claims(Judge(("not_stated", "")), "رقم المنحنى الأعلى يعني جريانًا أكبر", p, [], True)
    assert kept == "" and len(removed) == 1


# ------------------------------------------------------------------------------------------------ settings and model adapter
@pytest.mark.parametrize("env", [{"SFR_LLM_HOST": "https://api.example.com"}, {"SFR_LLM_HOST": "http://192.168.1.5:11434"},
                                 {"SFR_LLM_MODEL": "gpt-oss:120b-cloud"}, {"SFR_LLM_NUM_CTX": "many"}])
def test_only_local_inference_is_accepted(env):
    with pytest.raises(settings.SettingsError):
        settings.load(env)


def test_settings_from_the_environment():
    s = settings.load({"SFR_LLM_MODEL": "m:1", "SFR_LLM_NUM_GPU": "auto", "SFR_LLM_THINK": "true", "SFR_LLM_TIMEOUT_S": "5"})
    assert (s.model, s.num_gpu, s.think, s.model_timeout_s) == ("m:1", None, True, 5.0)


def test_no_cloud_provider_exists():
    assert set(llm.PROVIDERS) == {"ollama"}
    with pytest.raises(llm.ModelUnavailable):
        llm.create(settings.Settings(provider="openai"))


@pytest.fixture
def fake_ollama():
    """A small local HTTP server with scripted answers: {path: [(status, body), ...]}; the last one repeats."""
    plan, seen = {"/api/show": [(200, {"capabilities": ["completion", "tools", "thinking"], "details": {"family": "x"}})]}, []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            q = plan[self.path]
            code, body = q.pop(0) if len(q) > 1 else q[0]
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield plan, seen, settings.Settings(model="m:1", host=f"http://127.0.0.1:{srv.server_port}", model_timeout_s=5)
    srv.shutdown()
    srv.server_close()


def test_ollama_request_and_reply(fake_ollama):
    plan, seen, cfg = fake_ollama
    plan["/api/chat"] = [(200, {"message": {"content": " نعم ", "tool_calls": [{"function": {"name": "list_layers", "arguments": {}}}]}, "eval_count": 3})]
    r = llm.create(cfg).chat([{"role": "user", "content": "x"}], [{"type": "function"}])
    body = seen[-1][1]
    assert r.text == "نعم" and r.tool_calls[0].name == "list_layers" and r.stats["output_tokens"] == 3
    assert body["options"]["num_ctx"] == 12288 and body["options"]["num_gpu"] == 99 and body["think"] is False and body["stream"] is False


def test_gpu_memory_error_falls_back_to_automatic_placement(fake_ollama):
    plan, seen, cfg = fake_ollama
    plan["/api/chat"] = [(500, {"error": "unable to allocate CUDA memory"}), (200, {"message": {"content": "ok"}})]
    m = llm.create(cfg)
    assert m.chat([{"role": "user", "content": "x"}]).text == "ok" and m.num_gpu is None and "num_gpu" not in seen[-1][1]["options"]


def test_model_failures_have_their_own_errors(fake_ollama):
    plan, _, cfg = fake_ollama
    plan["/api/chat"] = [(500, {"error": "something else"})]
    with pytest.raises(llm.ModelError):
        llm.create(cfg).chat([{"role": "user", "content": "x"}])
    plan["/api/show"] = [(404, {"error": "not found"})]
    with pytest.raises(llm.ModelUnavailable, match="ollama pull"):
        llm.create(cfg).describe()
    plan["/api/show"] = [(200, {"capabilities": ["completion"]})]
    with pytest.raises(llm.ModelUnavailable, match="tool calling"):
        llm.create(cfg).describe()
    with pytest.raises(llm.ModelUnavailable, match="does not answer"):
        llm.create(settings.Settings(host="http://127.0.0.1:9")).describe()


# ------------------------------------------------------------------------------------------------ what the model reads
def test_the_model_reads_class_words_and_no_zero_counts():
    text = compose.for_model(near({"Very high": 9, "High": 2, "Low": 0}))
    assert "مرتفعة جدًا" in text and "Very high" not in text and ": 0" not in text


def test_state_block_names_tomorrow_in_local_time():
    block = state.state_block(state.new_context(), None, datetime(2026, 12, 16, 23, 30, tzinfo=ZoneInfo("Asia/Hebron")))
    assert "tomorrow = 2026-12-17" in block


def test_dialect_two_kilometres():
    assert arabic.read("ضمن كيلوين", TODAY).distances_m == {2000.0}


def test_internal_names_are_not_shown():
    ev = Evidence()
    assert "shows an internal name" in check_sentence("استخدم describe_layer لمعرفة المصدر.", ev)


def test_forecast_called_scenario_is_removed_also_after_an_unrelated_negation():
    ev = Evidence(modes={"forecast"})
    assert any("scenario" in p for p in check_sentence("النموذج لم يحسب جريانًا لهذا السيناريو المحدد.", ev))
    assert not check_sentence("هذا توقع وليس سيناريو.", ev)


def test_arabic_terms_are_given_only_for_terms_in_the_passages():
    from assistant import documents
    assert "dry floodproofing" in documents.glossary([{"passage": "Dry floodproofing is a poor choice"}])
    assert documents.glossary([{"passage": "rain"}]) == {}


def test_millimetres_are_not_read_as_a_negation():
    ev = Evidence(modes={"scenario"}, statuses=["runoff_at_school"])
    ev.add(9.675, "runoff", "mm")
    assert not check_sentence("في الموقع نفسه: 9.675 ملم من الجريان.", ev)
    assert check_sentence("لم يُحسب أي جريان عند المدرسة.", ev)


# ------------------------------------------------------------------------------------------------ corrections after the model comparison
def two_schools():
    rows = [{"school_id": f"NBL-100{i}", "name_en": n, "distance_m": d, "modelled_runoff": {"runoff_mm": 0.0, "status": "no_modelled_runoff"},
             "static_susceptibility": {"fhi_class": 5}} for i, (n, d) in enumerate([("alpha basic for girls", 41.4), ("beta secondary for boys", 342.8), ("gamma basic for boys", 984.2)])]
    return near({"Very high": 3}, None, rows)


def test_a_distance_must_stand_beside_its_own_school():
    ev = ev_of(two_schools())
    assert check_sentence("أقرب مدرسة هي NBL-1000 على بعد 41.4 م، والأبعد هي NBL-1002 على بعد 984.2 م.", ev) == []
    assert check_sentence("أقرب مدرسة على بعد 41.4 م (NBL-1000)، والأبعد على بعد 984.2 م (NBL-1002).", ev) == []
    assert any("belongs to" in p for p in check_sentence("أقرب مدرسة هي NBL-1000 على بعد 41.4 م، والأبعد هي NBL-1001 على بعد 984.2 م.", ev))


def test_the_model_reads_the_extreme_schools_with_their_ids():
    out = json.loads(compose.for_model(two_schools()))
    assert out["farthest_school"] == {"school_id": "NBL-1002", "name": "gamma basic for boys", "distance_m": 984.2} and out["nearest_school"]["school_id"] == "NBL-1000"


def test_latin_school_names_are_not_rewritten_in_lists_and_tables():
    ev = ev_of(two_schools())
    assert "alpha basic for girls" in fix_school_names("| NBL-1000 - ألفا الأساسية للبنات | 41.4 م |", ev)
    assert "gamma basic for boys" in fix_school_names("| غاما الأساسية | 984.2 م | مرتفعة جدًا |", ev)
    assert fix_school_names("NBL-1000 - القابلية مرتفعة جدًا", ev) == "NBL-1000 - القابلية مرتفعة جدًا"


def split_area():
    c = lambda n, word, km, pct: {"fhi_class": n, "class_en": word, "class_ar": compose.CLASS_AR[n], "area_km2": km, "pct_of_valid_area": pct}
    return {"ok": True, "tool": "area_by_class", "query": {"school_distance_m": 700}, "simple": {
        "message_ar": "ملخص.", "area_label_ar": "المنطقة", "area_km2": 100.0, "classes": [c(4, "High", 60.0, 60.0), c(5, "Very high", 40.0, 40.0)],
        "schools": {"school_distance_m": 700.0, "within": [c(4, "High", 15.0, 37.5), c(5, "Very high", 25.0, 62.5)],
                    "beyond": [c(4, "High", 45.0, 75.0), c(5, "Very high", 15.0, 25.0)]}}}


def test_a_percentage_keeps_the_zone_it_belongs_to():
    p = split_area()
    ev = ev_of(p)
    assert check_sentence("مساحة القابلية المرتفعة جدًا التي تبعد أكثر من 700 م عن المدارس هي 15 كم² (25٪ من المساحة الكلية).", ev)
    assert check_sentence("مساحة القابلية المرتفعة جدًا التي تبعد أكثر من 700 م عن المدارس هي 15 كم² (25٪ من هذه المنطقة).", ev) == []
    assert "أبعد من ذلك" in " ".join(compose.headline(p)) and len(compose.table(p)["columns"]) == 4
    assert "pct_of_this_zone_only" in compose.for_model(p)


def test_a_location_that_no_result_states_is_removed():
    ev = ev_of(profile())
    ev.words += " شو وضع المدرسه"
    assert check_sentence("المدرسة NBL-1145 تقع في جنوب نابلس.", ev) and check_sentence("المدرسة في محافظة طوباس.", ev)
    ev.words += " جنوب نابلس"
    assert check_sentence("المدرسة NBL-1145 تقع في جنوب نابلس.", ev) == []
    assert check_sentence("البيانات تغطي الضفة الغربية.", ev_of(profile())) == []


@pytest.mark.parametrize("sentence, good", [
    ("الجريان المحسوب لو نزل 80 ملم هو 25.289 ملم.", True), ("الجريان المحسوب هو 80 ملم.", False),
    ("هذا لا يضمن السلامة لأن المياه قد تصل من المرتفعات.", True), ("القابلية مرتفعة جدًا لأن المياه تصل من المرتفعات.", False)])
def test_rain_after_a_verb_and_cautions_are_not_removed(sentence, good):
    assert (check_sentence(sentence, ev_of(profile("scenario"))) == []) is good


def test_documents_may_speak_of_water_levels_but_promise_nothing():
    ev = Evidence(passages={1: {"passage": "Freeboard is a factor of safety above a flood level."}}, searched=True)
    assert check_sentence("هو هامش فوق ارتفاع مياه الفيضان [1].", ev) == []
    assert check_sentence("تذكر الوثيقة مبادئ التصميم الآمن للمدارس [1].", ev) == []
    assert check_sentence("المدرسة آمنة [1].", ev)


def test_question_words_are_not_places(guard):
    q = "قديش سكان سلفيت؟"
    d = guard.check("pcbs_indicator", {"indicator": "population_census", "geography": "قديش"}, turn(q))
    assert d.action == "reject" and d.reason == "question_word"
    d = guard.check("pcbs_indicator", {"indicator": "population_census", "geography": "قديش سكان سلفيت"}, turn(q))
    assert d.action == "call" and d.args["geography"] == "سلفيت" and d.repairs


DRY = {1: {"passage": "Dry floodproofing refers to methods to render a building envelope impermeable to floodwater."},
       2: {"passage": "As a general rule, dry floodproofing is a poor choice for new schools when elevation methods can be applied. "
                      "Floodproofing may be acceptable for retrofitting existing buildings under very limited circumstances."}}


def test_a_definition_is_not_a_recommendation_and_a_judgement_is_not_reversed():
    yes = Judge(("supported", "Dry floodproofing refers to methods"))
    for p in ({1: DRY[1]}, DRY):                                                # the source only describes it / another passage judges against it
        kept, _, removed = verify.check_claims(yes, "العزل الجاف طريقة مقبولة لحماية المباني [1].", p, [])
        assert kept == "" and removed
    kept, _, removed = verify.check_claims(Judge(("supported", "dry floodproofing is a poor choice for new schools")),
                                           "العزل الجاف خيار ضعيف للمدارس الجديدة [2].", DRY, [])
    assert "ضعيف" in kept and not removed


def test_an_excerpt_keeps_the_sentence_that_judges():
    filler = " ".join(f"Dry floodproofing detail number {i} describes panels, gaskets and pumps of the building." for i in range(40))
    text = f"{filler} As a general rule, dry floodproofing is a poor choice for new schools. {filler}"
    assert "poor choice" in documents.snippet(text, ["dry floodproofing"], 700)


def test_a_statement_is_kept_with_the_right_passage_number():
    class Second(Judge):
        n = 0
        def structured(self, messages, schema):
            if "proofs" in schema["properties"]:
                return proofs(messages)
            self.n += 1
            v = ("not_stated", "") if self.n == 1 else ("supported", "poor choice for new schools")
            return json.dumps({"checks": [{"n": 1, "evidence": v[1], "verdict": v[0]}]})
    kept, _, removed = verify.check_claims(Second(), "العزل الجاف ضعيف للمدارس الجديدة [1].", DRY, [])
    assert kept.endswith("[2].") and not removed


def test_documents_that_say_nothing_can_be_said():
    assert verify.nothing_found("لا توجد وثيقة في المشروع عن هذا الموضوع.") and verify.nothing_found("الوثائق لا تذكر تكلفة المشروع [2].")
    assert not verify.nothing_found("الوثائق لا تذكر التكلفة، لكنها تقول إن العزل مقبول.") and not verify.nothing_found("لا يوجد جريان محسوب.")
    kept, _, removed = verify.check_claims(Judge(), "لا توجد معلومات في الوثائق عن هذا الموضوع.", DRY, [], True)
    assert kept and not removed


def test_quotes_are_the_words_of_the_passage():
    p = "a building may sustain cata strophic damage. As a general rule, this is a poor choice."
    assert documents.verbatim("PASSAGE [1] catastrophic damage. As a general rule", p) == "cata strophic damage. As a general rule"
    assert documents.verbatim("No mention of construction costs", p) is None and documents.verbatim("supported", p) is None


def test_the_terms_of_the_question_go_into_the_search():
    assert documents.term_query("شو الفرق بين التعرض والهشاشة؟") == "exposure vulnerability definition"
    assert documents.term_query("كم مدرسة في سلفيت؟") is None


def test_normalising_keeps_the_letters_of_the_patterns():
    assert arabic.plain("الوثائق، فئة، مؤشر، أمطار، هٰذا") == "الوثائق، فئه، مؤشر، امطار، هذا"


def test_a_grouped_number_in_a_description_is_known():
    ev = Evidence()
    collect(ev, {"ok": True, "tool": "describe_layer", "query": {}, "simple": {"coverage": "West Bank, 563,470 valid cells"}})
    assert check_sentence("البيانات تغطي الضفة الغربية بـ 563,470 خلية صالحة.", ev) == []
    assert check_sentence("البيانات تغطي الضفة الغربية بـ 563,471 خلية صالحة.", ev)


def test_a_list_is_confirmed_by_the_sentence_that_lists():
    p = {1: {"passage": "The maps were derived. The criteria are: building age, storey height, yard size, number of pupils, and roof type. They were scored."}}
    class Short(Judge):
        n = 0
        def structured(self, messages, schema):
            if "proofs" in schema["properties"]:
                return proofs(messages)
            self.n += 1
            listing = "The maps were derived" not in messages[1]["content"]
            return json.dumps({"checks": [{"n": 1, "evidence": "building age, storey height, yard size", "verdict": "supported" if listing else "not_stated"}]})
    s = "المعايير هي: عمر المبنى، ارتفاع الطابق، مساحة الساحة، عدد الطلاب، ونوع السقف [1]."
    assert verify.check_claims(Short(), s, p, [])[0] == s
    kept, _, removed = verify.check_claims(Judge(("not_stated", "")), s, p, [])
    assert not kept and removed


def test_before_and_after_need_a_source():
    s = "سعة الاحتفاظ القصوى هي أقصى كمية ماء تحتفظ بها التربة قبل بدء الجريان السطحي [1]."
    quiet = {1: {"passage": "Where S is the potential maximum soil retention in the catchment."}}
    kept, _, removed = verify.check_claims(Judge(("supported", "S is the potential maximum soil retention")), s, quiet, [])
    assert "قبل" not in kept and kept.endswith("التربة [1].") and removed
    says = {1: {"passage": "S is the water held by the soil before runoff begins in the catchment."}}
    assert verify.check_claims(Judge(("supported", "S is the water held by the soil")), s, says, [])[0] == s


def test_two_citations_stand_together():
    p = {1: {"passage": "Schools need an emergency plan posted at the entrance."}, 3: {"passage": "Plans."}}
    assert verify.check_claims(Judge(("supported", "Schools need an emergency plan")), "المدرسة تحتاج خطة طوارئ [1]. [3]", p, [])[0] == "المدرسة تحتاج خطة طوارئ [1][3]."


def test_the_radius_is_not_the_distance_of_the_farthest_school():
    ev = ev_of(two_schools())
    assert not [p for p in check_sentence("أبعد مدرسة ضمن 2 كيلو هي NBL-1002 على بعد 984.2 م.", ev) if "farthest" in p]
    assert any("farthest" in p for p in check_sentence("أبعد مدرسة ضمن 2 كيلو هي على بعد 342.8 م.", ev))


def test_place_names_with_an_attached_preposition_are_candidates():
    assert "سبسطية" in arabic.name_candidates("لو شتت 75 ملم، شو بصير بسبسطية؟")
    assert arabic.name_candidates("قديش عدد سكان عصيرة الشمالية؟")[0] == "عصيرة الشمالية"
    assert arabic.name_candidates("شو وضع المدارس بكرا؟") == []


def test_a_passage_that_answers_is_found_only_with_its_own_words():
    p = {2: {"passage": "The weights were obtained by pairwise comparison of the criteria."}}
    class Finds:
        def __init__(self, q, yes=True): self.q, self.yes = q, yes
        def structured(self, messages, schema): return json.dumps({"quote": self.q, "passage": 2, "answers": self.yes})
    assert verify.answering_passage(Finds("obtained by pairwise comparison"), "؟", p, []) == (2, "obtained by pairwise comparison")
    assert verify.answering_passage(Finds("obtained from experts only"), "؟", p, []) is None
    assert verify.answering_passage(Finds("obtained by pairwise comparison", False), "؟", p, []) is None


def test_an_area_question_is_not_answered_with_a_number_of_schools(guard):
    args = {"group_by": "fhi_class", "area": {"type": "governorate", "name": "نابلس"}}
    d = guard.check("aggregate", args, turn("قديش مساحة القابلية المرتفعة ضمن 500 متر من المدارس بمحافظة نابلس؟"))
    assert d.action == "reject" and "area_by_class" in d.message
    assert guard.check("aggregate", args, turn("قديش عدد المدارس في كل فئة قابلية بمحافظة نابلس؟")).action == "call"


def test_a_share_may_be_written_as_percent():
    ev = Evidence(passages={1: {"passage": "Runoff starts for P > 0.2S in the catchment."}}, searched=True)
    assert check_sentence("الفاقد الأولي هو 20% من سعة الاحتفاظ [1].", ev) == []
    assert check_sentence("الفاقد الأولي هو 30% من سعة الاحتفاظ [1].", ev)


def test_approval_may_stand_in_the_next_sentence_that_refers_back():
    s = "النسبة كانت 0.07، فالأحكام مقبولة [1]."
    q = Judge(("supported", "The ratio was found to be 0.07"))
    assert verify.check_claims(q, s, {1: {"passage": "The ratio was found to be 0.07 here. This indicates that the judgements are acceptable."}}, [])[0] == s
    assert verify.check_claims(q, s, {1: {"passage": "The ratio was found to be 0.07 here. Good maps need more acceptable data."}}, [])[0] == ""


def test_the_right_half_of_a_sentence_is_kept():
    p = {1: {"passage": "Wet floodproofing allows water to enter the building to avoid structural damage."}}
    class Half(Judge):
        def structured(self, messages, schema):
            if "proofs" in schema["properties"]:
                return proofs(messages)
            whole = "أرخص" in messages[1]["content"].split("STATEMENTS:")[1]
            return json.dumps({"checks": [{"n": 1, "evidence": "allows water to enter the building", "verdict": "not_stated" if whole else "supported"}]})
    kept, _, removed = verify.check_claims(Half(), "العزل الرطب يسمح بدخول المياه للمبنى لتجنب أضرار الهيكل، وهو أرخص من العزل الجاف [1].", p, [])
    assert kept.endswith("الهيكل [1].") and "أرخص" not in kept and removed


def test_a_describing_word_is_not_a_place(guard):
    d = guard.check("search_places", {"query": "جديدة"}, turn("بدنا نفتح مدرسة جديدة قريبة من الوادي، شو النصيحة؟"))
    assert d.action == "reject" and d.reason == "describing_word"
    assert guard.check("search_places", {"query": "جديدة"}, turn("وين جديدة؟")).action == "call"


def test_no_school_without_runoff_means_every_school_has_it():
    ev = Evidence(groups=[{"total": 12, "by_fhi_class": {}, "by_runoff_status": {"runoff_at_school": 12}}])
    assert check_sentence("جميع المدارس لديها جريان محسوب (لا توجد مدارس بدون جريان).", ev) == []
    ev = Evidence(groups=[{"total": 12, "by_fhi_class": {}, "by_runoff_status": {"runoff_at_school": 11, "no_modelled_runoff": 1}}])
    assert check_sentence("جميع المدارس لديها جريان محسوب (لا توجد مدارس بدون جريان).", ev)


def test_an_empty_heading_in_the_middle_is_dropped():
    assert tidy("تم الترتيب.\n\nأهم النقاط:\n\nملاحظة: هذا سيناريو.") == "تم الترتيب.\n\nملاحظة: هذا سيناريو."
    assert "أهم النقاط" in tidy("أهم النقاط:\n- الأولى.\n\nملاحظة.")


CNP = {1: {"passage": "Q = (P − 0.2S)2\n(P + 0.8S) for P > 0.2S\nS = 25400\nCN − 254 \nWhere P is the daily rainfall (mm)."}}


def test_a_formula_keeps_the_brackets_of_its_source():
    kept, _, removed = verify.check_claims(Judge(), "السعة: S = 25400 / (CN - 254) [1].", CNP, [])
    assert "25400 / CN - 254" in kept and not removed
    s = "الجريان: Q = (P − 0.2S)² / (P + 0.8S) [1]."
    assert verify.check_claims(Judge(), s, CNP, [])[0] == s
    kept, _, removed = verify.check_claims(Judge(), "الجريان: Q = P − 0.2S² / P + 0.8S [1].", CNP, [])
    assert "0.2S" not in kept and removed


def test_a_document_sentence_may_list_the_classes():
    ev = ev_of(profile())
    ev.passages[1] = {"passage": "The map has five classes from very low to very high."}
    assert not [p for p in check_sentence("المؤشر يصنف إلى خمس فئات من منخفضة جدًا إلى مرتفعة جدًا [1].", ev) if "class" in p]


def test_runoff_is_not_called_a_depth():
    from assistant.evidence import fix_wording
    ev = ev_of(profile("scenario"))
    assert fix_wording("مع عمق متوسط 4.7 ملم وأقصى عمق 19 ملم.", ev) == "مع جريان متوسط 4.7 ملم وأقصى جريان 19 ملم."
    assert "عمق المياه" in fix_wording("لا يحسب النموذج أقصى عمق المياه.", ev)


def test_the_number_of_schools_with_the_same_runoff_is_known():
    rows = [{"school_id": f"NBL-20{i:02d}", "name_en": f"school {i}", "distance_m": 100.0 + i, "modelled_runoff": {"runoff_mm": q, "status": "runoff_at_school"},
             "static_susceptibility": {"fhi_class": 5}} for i, q in enumerate([32.0] * 7 + [0.397] * 5)]
    ev = ev_of(near({"Very high": 12}, None, rows))
    assert check_sentence("أكبر جريان محسوب هو 32 مم، وهو موجود لدى 7 مدارس.", ev) == []
    assert any("with this runoff" in p for p in check_sentence("أصغر جريان محسوب هو 0.4 ملم، وهو موجود لدى 7 مدارس.", ev))
    assert check_sentence("أكبر جريان محسوب هو 32 مم، وهو موجود لدى 8 مدارس.", ev)


def test_about_a_distance_and_the_second_nearest():
    ev = ev_of(two_schools())
    assert check_sentence("المدرسة الثانية الأقرب تبعد حوالي 340 متر.", ev) == []
    assert check_sentence("أقرب مدرسة تبعد 340 متر.", ev) and check_sentence("أقرب مدرسة تبعد حوالي 340 متر.", ev)
    assert "**alpha basic for girls**" in fix_school_names("هي: **ألفا الأساسية للبنات** (رمزها NBL-1000).", ev)


def test_no_home_folder_on_any_system_is_shown():
    from assistant.agent import _private
    for path, rest in ((r"C:\Users\someone\proj\x.tif", r"~\proj\x.tif"), ("/home/someone/proj/x.tif", "~/proj/x.tif"),
                       ("/Users/someone/proj/x.tif", "~/proj/x.tif"), ("/root/x.tif", "~/x.tif")):
        assert _private(f"cannot open '{path}'") == f"cannot open '{rest}'"
    assert _private("data/home/readme and /usr/share/proj") == "data/home/readme and /usr/share/proj"


@pytest.mark.parametrize("sentence", ["هذا يعني أن النموذج لا يتوقع تجمع ماء حول المدرسة.",
                                      "القابلية المرتفعة تعني أن الموقع معرض للخطر إذا حدثت أمطار.", "المدرسة في خطر."])
def test_water_collecting_and_at_risk_are_not_said_of_results(sentence):
    from assistant.evidence import Evidence, check_text
    kept, removed = check_text(sentence, Evidence(), set())
    assert kept == "" and removed[0]["problems"][0].startswith("forbidden claim")


# ---------------------------------------------------------------------------------------- initial abstraction (19 Dec, second round)
def test_initial_abstraction_has_one_name_everywhere():
    """Ia is infiltration, interception and surface storage: the tools, the tables and the glossary give it one name and never say
    that the soil alone holds it. The field name soil_holds_first_mm and its values stay (contract of the tools)."""
    from pathlib import Path
    from mcp_server.glossary import TERMS
    from mcp_server.tools.point_query import STATUS_TEXT
    name = "الفاقد الأولي قبل بدء الجريان (Ia)"
    assert TERMS["Ia_mm"]["name_ar"] == name and "Initial abstraction" in TERMS["Ia_mm"]["name_en"]
    for word in ("يتسرّب", "يعلق بالنبات", "الحفر الصغيرة"):
        assert word in TERMS["Ia_mm"]["plain_ar"]
    for word in ("infiltration", "interception", "surface depressions"):
        assert word in TERMS["Ia_mm"]["plain_en"]
    assert "الفاقد الأولي" in STATUS_TEXT["runoff_at_school"][1] and "initial abstraction" in STATUS_TEXT["runoff_at_school"][0]
    root = Path(__file__).resolve().parents[1]
    for f in ("assistant/compose.py", "assistant/agent.py", "app/mock_agent.py", "mcp_server/tools/point_query.py", "mcp_server/tools/area_tools.py",
              "mcp_server/glossary.py", "web/static/js/app.js", "web/static/js/home.js"):
        text = (root / f).read_text(encoding="utf-8")
        for old in ("تحتجزه التربة أول", "تحجزه التربة", "تحجز التربة", "لا تحتجزها التربة", "المطر الممتص", "soil holds first"):
            assert old not in text, (f, old)
        if f.startswith("app/") or f == "assistant/compose.py":
            assert name in text, f


@pytest.mark.parametrize("s, ok", [("الفاقد الأولي قبل بدء الجريان (Ia) هنا 18 ملم.", True), ("الفاقد الأولي هنا 80 ملم.", False), ("الفاقد الأولي 18 مم، والمطر 80 مم.", True)])
def test_initial_abstraction_values_are_checked_under_the_new_name(s, ok):
    ev = Evidence()
    collect(ev, {"tool": "school_profile", "simple": {"school_id": "NBL-1001", "part2_modelled_runoff": {
        "status": "runoff_at_school", "rain_mm": 80, "soil_holds_first_mm": 18, "runoff_mm": 25.289}}})
    assert (check_sentence(s, ev) == []) is ok, check_sentence(s, ev)
