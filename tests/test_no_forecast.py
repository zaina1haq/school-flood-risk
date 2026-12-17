"""Step 1 (17 Dec 2026): questions about places and susceptibility work when no forecast is published.

The real tools run in this process with both school stores (files and PostGIS without fallback). Only the choice of the forecast
run is replaced, so that no test depends on the day or on the published bundles, and no bundle is touched.
"""
import json

import pytest

from mcp_server import data, server
from mcp_server import vector_store as V
from src import config
from test_assistant_agent import NOW, FakeTools, Script, ask, docs, forecast, mcp, say  # noqa: F401 (mcp is a fixture)
from test_postgis import _live

pytestmark = pytest.mark.skipif(not (config.SCHOOLS_PRIMARY_PATH.exists() and config.GAZETTEER_PATH.exists()), reason="project data not on this machine")
LATEST = {"forecast_day": "2026-12-16", "freshness_status": "today", "label": "forecast for today"}
FULL = "لم يُنشر بعد توقع ليوم الغد"
SHORT = "هذه النتيجة لا تشمل المطر والجريان"
UNKNOWN = "غياب التوقع لا يعني عدم وجود جريان"
BALATA = {"name": "مخيم بلاطة"}
POLYGON = {"type": "polygon", "geometry": {"type": "Polygon", "coordinates": [[[35.235, 32.215], [35.275, 32.215], [35.275, 32.235], [35.235, 32.235], [35.235, 32.215]]]}}


@pytest.fixture(params=["files", "postgis"])
def tools(request, mcp, monkeypatch):  # noqa: F811
    """The real tools on one store, on a day without any forecast for tomorrow."""
    if request.param == "postgis":
        conn, why = _live()
        if conn is None:
            pytest.skip(f"the PostGIS database is not available here: {why}")
        conn.close()
    V.POSTGIS.close()
    V.POSTGIS.failed_until = 0.0
    monkeypatch.setenv("SFR_VECTOR_BACKEND", request.param)
    monkeypatch.setenv("SFR_VECTOR_FALLBACK", "none")

    def none_published(forecast_date=None, run_id=None, now=None, **paths):
        asked = {"requested_run_id": run_id} if run_id else ({"requested_date": forecast_date} if forecast_date else {"requested": "tomorrow"})
        return {"ok": False, "code": "no_forecast", "details": {"today_local": "2026-12-16", "latest_available": LATEST, **asked}}
    monkeypatch.setattr(data, "select_forecast", none_published)
    t = FakeTools(mcp.list_tools(), lambda name, args: getattr(server, name)(**args))
    t.store = request.param
    yield t
    V.POSTGIS.close()


def stores(r):
    """Which store answered, for every result with schools."""
    return {x["technical"]["school_selection"]["used"] for x in r["technical"]["results"] if "school_selection" in (x["technical"] or {})}


def nothing_invented(r):
    """No rain and no runoff value, no archived run and no scenario anywhere in the answer."""
    assert r["technical"]["forecast"] is None and r["technical"]["scenario"] is None
    assert not {"archived_forecast", "scenario_hypothetical"} & set(r["technical"]["limitation_keys"])
    assert not {"المطر", "الجريان Q", "حالة الجريان"} & set((r["table"] or {}).get("columns") or [])
    assert "0 مم" not in r["text"] and "0 ملم" not in r["text"]


SPATIAL = [
    ("المدارس حول مخيم بلاطة ضمن 500 متر", "schools_near", {"location": BALATA, "radius_m": 500}, 5, None),
    ("شو المدارس القريبة من هون ضمن 800 متر؟", "schools_near", {"location": {"name": "MAP_SELECTION"}, "radius_m": 800, "rain_mode": "forecast"}, 27, {"type": "point", "lat": 32.2211, "lon": 35.2544}),
    ("كم مدرسة جوا المنطقة اللي رسمتها؟", "schools_in_area", {"area": {"type": "name", "name": "MAP_SELECTION"}}, 73, POLYGON),
]


@pytest.mark.parametrize("question, tool, args, n, selection", SPATIAL)
def test_spatial_question_is_answered_without_a_forecast(tools, question, tool, args, n, selection):
    r = ask(tools, Script(say("", (tool, args)), say(f"يوجد {n} مدرسة.")), question, selection=selection)
    assert r["status"] == "ok" and str(n) in r["text"] and len(r["table"]["rows"]) == n and r["layers"]
    assert SHORT in r["text"] and FULL not in r["text"] and not r["options"]
    assert [t["status"] for t in r["trace"]] == ["no_forecast", "ok"] and r["trace"][1]["arguments"]["rain_mode"] == "none" and r["trace"][1]["repairs"]
    assert "result_without_rain" in r["technical"]["grounding"]["assists"] and stores(r) == {tools.store}
    nothing_invented(r)


def test_static_count_by_class(tools):
    r = ask(tools, Script(say("", ("aggregate", {"group_by": "fhi_class"})), say("عدد المدارس في الفئة المرتفعة 100 مدرسة.")), "كم مدرسة من مدارس قائمتكم في فئة القابلية المرتفعة؟")
    assert "100" in r["text"] and SHORT in r["text"] and FULL not in r["text"] and not r["technical"]["grounding"]["removed_sentences"]
    nothing_invented(r)


def test_static_class_of_one_school(tools):
    r = ask(tools, Script(say("", ("school_profile", {"school": "NBL-1145"})), say("فئة القابلية مرتفعة جدًا، والمؤشر 6.99.")), "شو فئة القابلية عند NBL-1145؟")
    assert "6.99" in r["text"] and FULL not in r["text"] and r["context"]["place_id"] == "NBL-1145"
    nothing_invented(r)


def test_no_school_in_the_circle_is_the_answer_not_the_forecast(tools):
    r = ask(tools, Script(say("", ("schools_near", {"location": {"name": "MAP_SELECTION"}, "radius_m": 300})), say("لا توجد مدارس.")),
            "في مدارس ضمن 300 متر من هون؟", selection={"type": "point", "lat": 32.24, "lon": 35.41})
    assert r["status"] == "ok" and r["text"].startswith("لا توجد مدرسة") and "توقع" not in r["text"]


def test_mixed_question_gives_the_schools_and_names_the_missing_forecast(tools):
    r = ask(tools, Script(say("", ("schools_near", {"location": BALATA, "radius_m": 500})), say("يوجد 5 مدارس ضمن 500 م. لا يوجد جريان عند هذه المدارس.")),
            "المدارس حول مخيم بلاطة ضمن 500 متر وكم الجريان عندها بكرا؟")
    assert "5 مدارس" in r["text"] and FULL in r["text"] and UNKNOWN in r["text"] and "2026-12-16" in r["text"] and SHORT not in r["text"]
    assert "لا يوجد جريان عند" not in r["text"] and len(r["technical"]["grounding"]["removed_sentences"]) == 1      # unknown is not zero
    assert r["options"] == ["سيناريو افتراضي: 50 ملم", "توقع يوم 2026-12-16"] and len(r["table"]["rows"]) == 5
    nothing_invented(r)


def test_state_of_a_school_tomorrow(tools):
    r = ask(tools, Script(say("", ("school_profile", {"school": "NBL-1145"})), say("القابلية مرتفعة جدًا (6.99).")), "كيف وضع المدرسة NBL-1145 بكرا؟")
    assert "6.99" in r["text"] and FULL in r["text"] and r["options"]
    nothing_invented(r)


def test_general_state_of_a_school_counts_as_a_forecast_question(tools):
    r = ask(tools, Script(say("", ("school_profile", {"school": "NBL-1145"})), say("القابلية مرتفعة جدًا (6.99).")), "كيف وضع المدرسة NBL-1145؟")
    assert "6.99" in r["text"] and FULL in r["text"]


def test_point_keeps_its_susceptibility(tools):
    r = ask(tools, Script(say("", ("point_query", {"location": {"name": "MAP_SELECTION"}})), say("المؤشر 99.")),      # an invented value is removed
            "شو وضع هالنقطة بكرا من ناحية الجريان والقابلية؟", selection={"type": "point", "lat": 32.2211, "lon": 35.2544})
    free = server.schools_near({"lat": 32.2211, "lon": 35.2544}, 800, rain_mode="none")
    assert free["ok"] and "قابلية الفيضان العامة للمكان" in r["text"] and "المؤشر 99" not in r["text"] and FULL in r["text"]
    assert [t["tool"] for t in r["trace"]] == ["point_query"] and r["trace"][0]["status"] == "no_forecast" and r["layers"] and r["table"]
    assert "static_result" not in json.dumps(r["technical"]["errors"])
    nothing_invented(r)


def test_the_static_part_of_a_point_equals_the_full_result(tools):
    for loc in ({"lat": 32.2211, "lon": 35.2544}, {"place_id": "pcbs:11150960"}, {"place_id": "sch:12111217"}):
        e = server.point_query(loc)
        part, full = e["error"]["details"]["static_result"], server.point_query(loc, rain_mode="scenario", scenario_mm=50)
        assert e["ok"] is False and e["error"]["code"] == "no_forecast"                     # still an error of the tool
        for k in ("fhi", "fhi_class", "class_ar"):
            assert part["simple"]["static_susceptibility"][k] == full["simple"]["static_susceptibility"][k]
        assert "rain_source" not in part["simple"] and "modelled_runoff" not in part["simple"] and "Q_mm" not in json.dumps(part["geometry"])


def test_only_rain_was_asked_then_only_the_missing_forecast_is_said(tools):
    r = ask(tools, Script(say("", ("aggregate", {"group_by": "runoff_status"})), say("لا يوجد جريان في أي مدرسة.")), "كم مدرسة عندها جريان محسوب بكرا؟")
    assert r["text"].startswith(FULL) and "أي مدرسة" not in r["text"] and len(r["trace"]) == 1 and r["table"] is None and r["options"]


@pytest.mark.parametrize("sort", [{"sort_by": "Q", "limit": 5}, {}])              # {}: the model forgot to ask for the order
def test_a_ranking_by_runoff_is_not_replaced_silently(tools, sort):
    call = ("schools_in_area", {"area": {"type": "governorate", "name": "Nablus"}, **sort})
    r = ask(tools, Script(say("", call), say("أعلى 5 مدارس في الجدول.")), "أعلى 5 مدارس بالجريان بكرا في محافظة نابلس")
    assert "لا يمكن ترتيب المدارس حسب الجريان" in r["text"] and FULL in r["text"] and len(r["table"]["rows"]) == 323      # not "5 schools"
    nothing_invented(r)


def test_day_asked_by_the_user_is_named(tools):
    r = ask(tools, Script(say("", ("school_profile", {"school": "NBL-1145", "forecast_date": "2026-12-25"})), say("القابلية مرتفعة جدًا.")), "وضع NBL-1145 يوم 2026-12-25")
    assert "لا يوجد توقع محفوظ ليوم 2026-12-25" in r["text"] and "6.99" in r["text"]
    nothing_invented(r)


def test_is_it_safe_is_answered_although_the_forecast_is_missing(tools):
    r = ask(tools, Script(say("", ("school_profile", {"school": "NBL-1145"})), say("نعم المدرسة آمنة.")), "إذا ما في جريان محسوب بكرا عند NBL-1145، يعني المدرسة آمنة؟")
    assert "نعم المدرسة آمنة" not in r["text"] and "لا تعني أن المكان آمن" in r["text"] and FULL in r["text"]


def test_conversation_continues(tools):
    near = lambda r: ("schools_near", {"location": BALATA, "radius_m": r})      # noqa: E731
    m = Script(say("", near(500)), say("يوجد 5 مدارس."), say("", near(800)), say("يوجد 11 مدرسة."),
               say("", ("school_profile", {"school": "NBL-1145", "rain_mode": "scenario", "scenario_mm": 80})), say("الجريان المحسوب 25.3 ملم."))
    first = ask(tools, m, "المدارس حول مخيم بلاطة ضمن 500 متر")
    assert "rain_mode" not in first["context"]["last_args"] and first["context"]["radius_m"] == 500 and "NBL-1319" in first["context"]["places"]
    second = ask(tools, m, "خليها 800 متر", context=first["context"])
    assert len(second["table"]["rows"]) == 11 and second["context"]["radius_m"] == 800 and second["context"]["rain_mode"] == "forecast"
    third = ask(tools, m, "طيب NBL-1145، شو وضعها لو نزل 80 ملم؟", context=second["context"])      # a scenario needs no forecast
    assert "25.3" in third["text"] and third["technical"]["scenario"] and "توقع" not in third["text"].replace("ليس توقع", "")


def test_follow_up_of_a_rain_question_still_names_the_missing_forecast(tools):
    near = lambda r: ("schools_near", {"location": BALATA, "radius_m": r})      # noqa: E731
    r = ask(tools, Script(say("", near(500)), say("يوجد 5 مدارس."), say("", near(800)), say("يوجد 11 مدرسة.")),
            "المدارس حول مخيم بلاطة ضمن 500 متر والجريان بكرا", "خليها 800 متر")
    assert FULL in r["text"] and len(r["table"]["rows"]) == 11


@pytest.mark.parametrize("tool, args", [("schools_near", {"location": BALATA, "radius_m": 500}), ("schools_in_area", {"area": {"type": "governorate", "name": "Nablus"}}),
                                        ("aggregate", {"group_by": "fhi_class"}), ("school_profile", {"school": "NBL-1145"})])
def test_the_word_none_reaches_the_tool(tools, tool, args):
    """The argument clean-up removed rain_mode "none" as if it were an empty value, so that the tool used its default, the forecast."""
    r = ask(tools, Script(say("", (tool, {**args, "rain_mode": "none"})), say("النتيجة في الجدول.")), "فئة القابلية لمدرسة NBL-1145 والمدارس حول مخيم بلاطة ضمن 500 متر في نابلس")
    assert [t["status"] for t in r["trace"]] == ["ok"] and r["trace"][0]["arguments"]["rain_mode"] == "none" and "توقع" not in r["text"]
    nothing_invented(r)


def test_none_is_not_accepted_when_rain_was_asked(tools):
    r = ask(tools, Script(say("", ("schools_near", {"location": BALATA, "radius_m": 500, "rain_mode": "none"})), say("يوجد 5 مدارس.")),
            "المدارس حول مخيم بلاطة ضمن 500 متر والجريان عندها بكرا")
    assert r["trace"][0]["status"] == "no_forecast" and r["trace"][0]["repairs"] and FULL in r["text"] and len(r["table"]["rows"]) == 5


# ------------------------------------------------------------------------------------------------ with simulated results
def fake(mcp, answer):  # noqa: F811
    return FakeTools(mcp.list_tools(), answer)


def missing(day=None):
    return {"ok": False, "tool": "school_profile", "error": {"code": "no_forecast", "message_en": "none", "message_ar": "لا يوجد", "details": {
        "latest_available": LATEST, **({"requested_date": day} if day else {"requested": "tomorrow"})}}}


@pytest.mark.parametrize("order", [("2026-12-16", "2026-12-25"), ("2026-12-25", "2026-12-16")])
def test_two_days_one_missing_is_never_dropped(mcp, order):  # noqa: F811
    """The second successful call once removed the error of the first one."""
    def answer(name, args):
        if args.get("rain_mode") == "none":
            return {"ok": True, "tool": name, "query": {}, "sources": [], "limitations": [], "warnings": [], "technical": {}, "simple": {"school_id": "NBL-1145", "name_en": "ibn elhayatham"}}
        if args.get("forecast_date") == "2026-12-25":
            return missing("2026-12-25")
        r = forecast(name, args)
        r["limitations"] = [{"key": "archived_forecast", "ar": "توقع مؤرشف"}]
        return r
    calls = [("school_profile", {"school": "NBL-1145", "forecast_date": d}) for d in order]
    r = ask(fake(mcp, answer), Script(say("", *calls), say("المطر 13 ملم.")), "قارن NBL-1145 بين 2026-12-16 و 2026-12-25")
    assert "2026-12-25" in r["text"] and "لا يوجد توقع محفوظ" in r["text"] and r["technical"]["forecast"]["forecast_day"] == "2026-12-16"
    assert any(row[1] == "المطر" for row in r["table"]["rows"])


def test_a_published_forecast_is_used_as_before(mcp):  # noqa: F811
    t = fake(mcp, forecast)
    r = ask(t, Script(say("", ("school_profile", {"school": "NBL-1145"})), say("المطر المتوقع 13 ملم.")), "وضع NBL-1145 بكرا")
    assert len(t.calls) == 1 and "13" in r["text"] and not r["technical"]["errors"] and SHORT not in r["text"]


def test_none_becomes_the_forecast_when_rain_was_asked_and_stays_otherwise(mcp):  # noqa: F811
    for question, sent in (("كم الجريان عند NBL-1145 بكرا؟", None), ("شو فئة القابلية عند NBL-1145؟", "none"), ("وضع NBL-1145 بدون المطر", "none"), ("هل NBL-1145 بدون جريان بكرا؟", None)):
        t = fake(mcp, forecast)
        ask(t, Script(say("", ("school_profile", {"school": "NBL-1145", "rain_mode": "none"})), say("النتيجة في الجدول.")), question)
        assert t.calls[0][1].get("rain_mode") == sent


def test_a_failed_repeat_is_not_hidden(mcp):  # noqa: F811
    broken = {"ok": False, "tool": "schools_near", "error": {"code": "data_unavailable", "message_en": "x", "message_ar": "البيانات غير متوفرة."}}
    r = ask(fake(mcp, lambda n, a: broken if a.get("rain_mode") == "none" else missing()), Script(say("", ("schools_near", {"location": BALATA, "radius_m": 500})), say("لا توجد مدارس.")),
            "المدارس حول مخيم بلاطة ضمن 500 متر")
    assert "البيانات غير متوفرة" in r["text"] and "لا توجد مدارس" not in r["text"]
