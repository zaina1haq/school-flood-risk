"""Three general corrections of 20 December 2026: zero in words, complete place names, the record of the forecast.

The wordings here are not those of an evaluation set."""
import json
from datetime import date

import pytest

from assistant import arabic, compose, safeguard
from assistant.guard import whole_name
from mcp_server.gazetteer import normalize
from tests.test_assistant_agent import Script, ask, fake, have_data, mcp, say  # noqa: F401
from tests.test_assistant_units import guard, turn  # noqa: F401

TODAY = date(2026, 12, 20)


# ---------------------------------------------------------------------------------------------- zero as a word
@pytest.mark.parametrize("text", ["إذا نزل صفر ملم", "افترض مطر صفر", "لو كان المطر يساوي صفر عند المدرسة", "if it rains zero mm", "suppose the rainfall is zero", "لو نزل 0 ملم"])
def test_zero_is_an_amount_of_rain(text):
    assert arabic.read(text, TODAY).rain_mm == {0.0}


@pytest.mark.parametrize("text", ["ليش قيمة الجريان صفر هون؟", "إذا كان الجريان صفر شو يعني؟", "ليش المطر صفر بكرا؟", "if the runoff is zero, is it safe?",
                                  "لو المسافة صفر", "قيمة FHI صفر؟", "لو المطر 0.5"])
def test_zero_of_something_else_is_no_rain(text):
    assert 0.0 not in arabic.read(text, TODAY).rain_mm


def test_other_amounts_stay():
    assert arabic.read("لو نزل 10 ملم", TODAY).rain_mm == {10.0} and arabic.read("لو نزل 100 ملم والجريان صفر", TODAY).rain_mm == {100.0}
    assert arabic.read("صفر", TODAY).bare == {0.0}                              # the answer to "how much rain?"


def test_a_scenario_of_zero_is_accepted_and_kept(guard):  # noqa: F811
    d = guard.check("school_profile", {"school": "NBL-1145", "rain_mode": "scenario", "scenario_mm": 0}, turn("إذا المطر صفر، شو الجريان عند NBL-1145؟"))
    assert d.action == "call" and d.args["scenario_mm"] == 0
    d = guard.check("school_profile", {"school": "NBL-1146"}, turn("ومدرسة NBL-1146؟", {"rain_mode": "scenario", "scenario_mm": 0.0}))
    assert d.action == "call" and d.args["rain_mode"] == "scenario" and d.args["scenario_mm"] == 0
    d = guard.check("school_profile", {"school": "NBL-1145", "rain_mode": "scenario", "scenario_mm": 30}, turn("شو بصير لو شتّت عند NBL-1145؟"))
    assert d.action == "clarify" and d.reason == "needs_rain"                    # no amount: still asked


@have_data
def test_zero_rain_end_to_end(mcp):  # noqa: F811
    r = ask(mcp, Script(say("", ("school_profile", {"school": "NBL-1145", "rain_mode": "scenario", "scenario_mm": 0})), say("الجريان المحسوب 0 ملم في هذا السيناريو.")), "كم الجريان عند NBL-1145 إذا كان المطر صفر؟")
    assert r["status"] == "ok" and r["technical"]["scenario"]["scenario_mm"] == 0 and compose.SCENARIO_LABEL in r["text"]


# ---------------------------------------------------------------------------------------------- complete names
@pytest.mark.parametrize("name, text, found", [
    ("بيتا", "المدارس القريبة من بيتا", True), ("بيتا", "شو في مدارس ببيتا؟", True), ("بيتا", "بيتا وحوارة", True), ("حوارة", "بيتا وحوارة", True), ("بيت فوريك", "حول بيت فوريك", True),
    ("اللبن الشرقية", "المدارس في اللبن الشرقية", True), ("البيرة", "رام الله والبيرة", True), ("نابلس", "لنابلس", True), ("Beita", "schools near Beita?", True), ("عورتا", "من عورتا", True),
    ("بيت", "المدارس القريبة من بيتا", False), ("حوار", "حول حوارة", False), ("عصير", "حول عصيرة الشمالية", False), ("Beit", "schools near Beita", False), ("قبل", "ضمن 500 متر من قبلان", False)])
def test_a_name_must_be_complete(name, text, found):
    assert whole_name(normalize(name), normalize(text)) is found


def test_a_cut_name_is_sent_back(guard):  # noqa: F811
    for tool, args in (("search_places", {"query": "حوار"}), ("schools_near", {"location": {"name": "حوار"}, "radius_m": 700})):
        d = guard.check(tool, args, turn("شو المدارس ضمن 700 متر من حوارة؟"))
        assert d.action == "reject" and d.reason == "name_not_from_user"
    assert guard.check("schools_near", {"location": {"name": "حوارة"}, "radius_m": 700}, turn("شو المدارس ضمن 700 متر من حوارة؟")).action == "call"


@have_data
@pytest.mark.parametrize("question, short, full", [("المدارس ضمن 900 متر من قبلان", "قبل", "قبلان"), ("المدارس ضمن 900 متر من بيت فوريك", "بيت", "بيت فوريك")])
def test_the_model_gets_the_complete_name(mcp, question, short, full):  # noqa: F811
    m = Script(say("", ("search_places", {"query": short})), say("", ("schools_near", {"location": {"name": full}, "radius_m": 900, "rain_mode": "none"})), say("هذه المدارس القريبة."))
    r = ask(mcp, m, question)
    assert [t["status"] for t in r["trace"]] == ["rejected", "ok"] and full in m.seen[1][-1]["content"] and r["status"] == "ok"


@have_data
def test_a_complete_name_is_never_sent_back(mcp):  # noqa: F811
    r = ask(mcp, Script(say("", ("schools_near", {"location": {"name": "بيتا"}, "radius_m": 900, "rain_mode": "none"})), say("هذه المدارس القريبة.")), "المدارس ضمن 900 متر من بيتا")
    assert [t["status"] for t in r["trace"]] == ["ok"]


# ---------------------------------------------------------------------------------------------- the record of the forecast
@pytest.mark.parametrize("question", ["متى آخر تحديث للتوقعات؟", "من وين جايبين توقعات المطر؟", "التوقع المستخدم لأي يوم؟", "ما مصدر توقع الأمطار وتاريخ تشغيله؟",
                                      "What is the source and date of the rain forecast?", "Which period does the forecast cover?"])
def test_questions_about_the_forecast_itself(question):
    assert safeguard.asks_forecast_record(question)


@pytest.mark.parametrize("question", ["شو توقعات المطر بكرا؟", "كم المطر المتوقع غدا في نابلس؟", "متى سينزل المطر حسب التوقعات؟", "ما مصادر بيانات المشروع؟", "ما مصدر بيانات السكان؟",
                                      "ما توقعات الأمطار اليوم؟", "شو الفرق بين التوقع والسيناريو؟", "كيف تحسبون الجريان من توقعات المطر؟", "أي مدارس عليها جريان حسب التوقع وما تاريخه؟",
                                      "لماذا استخدمتم توقعات ECMWF وليس غيرها؟", "How accurate is the forecast source?", "ما مصدر مؤشر خطر الفيضان؟"])
def test_other_questions_go_the_normal_way(question):
    assert not safeguard.asks_forecast_record(question)


RECORD = {"simple": {"rain_source": {"mode": "forecast", "forecast_day": "2026-12-17", "model_run_utc": "2026-12-16T06:00Z", "label_ar": "توقع الغد (2026-12-17)"}},
          "technical": {"rain": {"window_start_utc": "2026-12-16T22:00Z", "window_end_utc": "2026-12-17T22:00Z", "window_hours": 24,
                                 "forecast_freshness": {"provider": {"checked_utc": "2026-12-16T12:20Z"}}}}}


def test_the_record_is_copied_with_local_times():
    t = compose.forecast_record(RECORD)
    assert "2026-12-17 الساعة 00:00 إلى 2026-12-18 الساعة 00:00" in t and "2026-12-16 الساعة 06:00" in t and "2026-12-16 الساعة 14:20" in t and "ECMWF" in t and "Open-Meteo" in t
    assert compose.forecast_record({"simple": {"rain_source": {"mode": "scenario", "rain_mm": 50}}}) is None and compose.forecast_record({}) is None


def record_tool(payload):
    return lambda name, args: {"ok": True, "tool": "aggregate", "query": {}, "limitations": [], "sources": [{"key": "moe_schools", "name": "schools"}, {"key": "forecast", "name": "Open-Meteo"}], **payload}


def test_the_agent_answers_from_the_record_without_the_model(fake):  # noqa: F811
    m = Script(say("التوقع ليوم 2020-01-01."))
    r = ask(fake(record_tool(RECORD)), m, "ما تاريخ التوقع المستخدم وما مصدره؟")
    assert "2026-12-17" in r["text"] and not m.seen and r["table"] is None and [s["title"] for s in r["sources"]] == ["Open-Meteo"]
    assert r["technical"]["forecast"]["forecast_day"] == "2026-12-17" and not r["context"]["last_tool"]


def test_no_published_forecast_is_said_and_never_replaced(fake):  # noqa: F811
    missing = {"ok": False, "tool": "aggregate", "query": {}, "error": {"code": "no_forecast", "message_en": "none", "message_ar": "", "details": {
        "requested_date": "2026-12-17", "latest_available": {"forecast_day": "2026-12-15", "freshness_status": "past"}}}}
    r = ask(fake(lambda name, args: missing), Script(), "ما تاريخ التوقع المستخدم وما مصدره؟")
    assert "لا يوجد توقع محفوظ ليوم 2026-12-17" in r["text"] and "مؤرشف" in r["text"] and "التوقع المستخدم حاليًا" not in r["text"]
