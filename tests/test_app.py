"""Step 9.2 / H9: the interface contract, the test assistant over the real MCP tools, and the Streamlit app."""
import re
from pathlib import Path

import pytest

from src import config

from app import components as ui
from app.contract import (MAX_OPTIONS, NO_RUNOFF_SENTENCE, RESPONSE_KEYS, SCENARIO_LABEL, empty_response,
                          normalize_response, validate_response)

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not config.GAZETTEER_PATH.exists() or not config.SCHOOLS_PRIMARY_PATH.exists(),
                                reason="gazetteer or school layer not on this machine")
NABLUS_POINT = {"type": "point", "lon": 35.2544, "lat": 32.2211}
BOX = {"type": "polygon", "geometry": {"type": "Polygon", "coordinates": [
    [[35.24, 32.21], [35.27, 32.21], [35.27, 32.23], [35.24, 32.23], [35.24, 32.21]]]}}


def ask(text, selection=None, context=None):
    from app.mock_agent import answer
    r = answer([{"role": "user", "content": text}], selection, context)
    assert validate_response(r) == [], validate_response(r)
    return r


def tools(r):
    return [(t["tool"], t["status"]) for t in r["trace"]]


# ------------------------------------------------------------------ contract

def test_empty_response_is_valid():
    assert validate_response(empty_response("نص")) == []
    assert set(empty_response()) == set(RESPONSE_KEYS)


def test_validate_catches_bad_responses():
    bad = empty_response("نص")
    bad["status"] = "maybe"
    assert "status" in " ".join(validate_response(bad))
    bad = empty_response("نص")
    bad["options"] = ["a", "b", "c", "d", "e"]
    bad["layers"] = [{"kind": "schools", "geojson": {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [174000.0, 182000.0]}, "properties": {}}]}}]
    bad["table"] = {"columns": ["a", "b"], "rows": [[1]] * 324}
    bad["technical"] = {"scenario": {"rain_mode": "scenario", "scenario_mm": 50}}
    problems = " | ".join(validate_response(bad))
    for needle in ("at most 4 options", "EPSG:4326", "one value per column", "more than 323 rows", SCENARIO_LABEL):
        assert needle in problems


def test_validate_requires_the_no_runoff_sentence():
    r = empty_response("نص")
    r["table"] = {"columns": ["status"], "rows": [["no_modelled_runoff"]]}
    assert "guarantee of safety" in " ".join(validate_response(r))
    r["limitations"] = [NO_RUNOFF_SENTENCE]
    assert validate_response(r) == []


@pytest.mark.parametrize("status, archived_needed", [("past", True), ("today", False), ("later", False), ("tomorrow", False)])
def test_only_a_past_day_is_an_archived_forecast(status, archived_needed):
    """H9-3 (Zaina, 16 Dec): a forecast for today or a later day is not tomorrow's, but it is not archived either."""
    r = empty_response("نص")
    r["technical"] = {"forecast": {"run_id": "x", "forecast_day": "2026-12-17", "freshness_status": status,
                                   "targets_tomorrow": status == "tomorrow", "model_run_utc": "2026-12-16T00:00Z"},
                      "limitation_keys": []}
    problems = " ".join(validate_response(r))
    assert ("archived_forecast" in problems) is archived_needed
    r["limitations"], r["technical"]["limitation_keys"] = ["مؤرشف"], ["archived_forecast"]
    assert validate_response(r) == []


def test_school_selection_and_postgis_warning():
    agent_tech = {"results": [{"tool": "schools_near", "technical": {"school_selection": {
        "requested": "postgis", "used": "postgis", "predicate": "ST_DWithin", "fallback_reason": None}}}],
        "warnings": []}
    assert ui.school_selection_notes(agent_tech) == ["schools_near: اختيار المدارس: قاعدة البيانات PostGIS (ST_DWithin)"]
    fallback = {"mcp_technical": {"school_selection": {"requested": "postgis", "used": "files", "predicate": None,
                                                       "fallback_reason": "no_connection"}},
                "warnings": ["postgis_unavailable_files_used"]}
    assert "no_connection" in ui.school_selection_notes(fallback)[0]
    assert ui.warning_notes(fallback) == ["قاعدة البيانات غير متاحة الآن؛ استُخدمت الملفات المحلية بالقواعد نفسها."]
    assert ui.school_selection_notes({"results": [{"tool": "point_query", "technical": {}}]}) == []
    docs = {"results": [{"tool": "search_documents", "technical": {"index": {"store": {
        "requested": "pgvector", "used": "files", "build_id": None, "fallback_reason": "no_connection"}}}}],
        "warnings": ["pgvector_unavailable_files_used"]}
    assert "no_connection" in ui.document_store_notes(docs)[0] and len(ui.warning_notes(docs)) == 1
    assert ui.document_store_notes({"mcp_technical": {"index": {"store": {"used": "pgvector"}}}}) == [
        "البحث في الوثائق: قاعدة البيانات (pgvector)"]


def test_normalize_accepts_plan_key_names():
    r = normalize_response({"answer_text": "مرحبا", "map_layers": [], "table": None, "tool_trace": []})
    assert r["text"] == "مرحبا" and validate_response(r) == []
    assert normalize_response(None)["status"] == "error"


def test_interface_never_selects_forecast_files():
    """AUD2-F10: no part of the interface reads results/, screening tables or the forecast pointer."""
    for p in (ROOT / "app").glob("*.py"):
        src = p.read_text(encoding="utf-8")
        assert not re.search(r"RESULTS|school_screening|forecast_latest|FORECAST_POINTER|wb_R_|wb_Q_", src), p.name


# ------------------------------------------------------------------ test assistant over the MCP tools

def test_point_selection_reaches_the_tools():
    r = ask("شو الوضع هون؟", NABLUS_POINT)
    assert tools(r)[0][0] == "point_query"
    assert r["layers"][0]["id"] == "selection"                                    # H9 item 10
    if tools(r)[0][1] == "no_forecast":                                           # §5 no_forecast mapping
        assert r["status"] == "ok" and "لا يوجد توقع منشور" in r["text"]
        assert any(o.startswith("سيناريو افتراضي") for o in r["options"]) and len(r["options"]) <= MAX_OPTIONS
    else:
        assert r["technical"]["forecast"]["targets_tomorrow"] is True


def test_scenario_is_labelled_and_follow_up_keeps_the_place():
    first = ask("شو الوضع هون؟", NABLUS_POINT)
    r = ask("سيناريو افتراضي 50 مم", context=first["context"])
    assert tools(r) == [("point_query", "ok")] and r["trace"][0]["arguments"]["scenario_mm"] == 50
    assert SCENARIO_LABEL in r["text"] and r["technical"]["scenario"]["scenario_mm"] == 50
    assert r["technical"]["forecast"] is None
    assert "الجزء 1" in r["text"] and "الجزء 2" in r["text"]                       # two parts side by side


def test_never_chooses_a_radius():
    r = ask("المدارس", NABLUS_POINT)
    assert r["status"] == "clarify" and r["trace"] == [] and len(r["options"]) <= MAX_OPTIONS
    r = ask("ضمن 500 م", context=r["context"])
    assert tools(r)[-1] == ("schools_near", "ok") and r["trace"][-1]["arguments"]["radius_m"] == 500
    n500 = len(r["table"]["rows"])
    r = ask("غيّر إلى 800 م", context=r["context"])
    assert r["trace"][-1]["arguments"]["radius_m"] == 800 and len(r["table"]["rows"]) >= n500


def test_named_point_place_needs_a_distance():
    r = ask("المدارس في بيتا")
    assert r["status"] == "clarify" and ("schools_in_area", "needs_radius") in tools(r)
    r = ask("ضمن 1 كم", context=r["context"])
    assert r["trace"][-1]["tool"] == "schools_near" and r["trace"][-1]["arguments"]["radius_m"] == 1000


def test_ambiguous_place_gives_at_most_four_choices():
    r = ask("عصيرة")
    assert r["status"] == "clarify" and 2 <= len(r["options"]) <= MAX_OPTIONS
    r2 = ask(r["options"][0], context=r["context"])
    assert r2["trace"] and r2["trace"][0]["tool"] != "search_places"


def test_polygon_classes_and_schools():
    r = ask("مساحة الفئات", BOX)
    assert tools(r) == [("area_by_class", "ok")] and r["table"]["columns"][0] == "الفئة"
    assert sum(row[-1] for row in r["table"]["rows"]) == pytest.approx(100, abs=0.1)
    r = ask("المدارس هنا سيناريو 50 مم", BOX)
    assert ("schools_in_area", "ok") in tools(r) and 0 < len(r["table"]["rows"]) <= 323


def test_school_card_and_no_runoff_sentence():
    r = ask("NBL-1001 سيناريو 5 مم")
    assert tools(r) == [("school_profile", "ok")]
    assert "no_runoff_not_safe" in r["technical"]["limitation_keys"]
    assert NO_RUNOFF_SENTENCE in r["limitations"]


def test_pcbs_published_level_only():
    r = ask("سكان حوارة")
    assert tools(r) == [("pcbs_indicator", "ok")] and r["table"]["rows"][0][4] > 0 and r["sources"]
    r = ask("عدد المدارس في بيتا")
    assert tools(r) == [("pcbs_indicator", "incompatible_geography")] and r["status"] == "ok"
    assert "المحافظة" in r["text"] and r["options"] == ["عدد المدارس في نابلس"]


def test_counts_by_group_and_outside_coverage():
    r = ask("المدارس حسب الفئة بدون مطر")
    assert tools(r) == [("aggregate", "ok")] and sum(row[1] for row in r["table"]["rows"]) == 323
    r = ask("x", {"type": "point", "lon": 34.4, "lat": 31.4})
    assert tools(r)[0][1] == "outside_coverage" and r["status"] == "ok"


# ------------------------------------------------------------------ interface pieces

def test_base_map_is_static():
    g = ui.schools_base()
    assert len(g) == 323 and set(g.columns) == {"school_id", "label", "fhi_class", "geometry"}
    assert g["fhi_class"].value_counts().to_dict() == {5: 189, 4: 100, 3: 33, 2: 1}


def test_map_draws_response_layers():
    r = ask("ضمن 500 م", context=ask("المدارس", NABLUS_POINT)["context"])
    html = ui.build_map(layers=r["layers"]).get_root().render()
    assert "leaflet.draw" in html.lower() and "OpenStreetMap" in html


def test_badge_and_limitations_split():
    assert ui.forecast_badge({"scenario": {"rain_mode": "scenario", "scenario_mm": 50}}).find("ليس توقعاً") > 0
    fc = {"forecast_day": "2026-12-12", "freshness_status": "past", "model_run_utc": "2026-12-11T06:00Z",
          "provider": {"status": "unverified"}}
    assert "مؤرشف" in ui.forecast_badge({"forecast": fc})
    must, rest = ui.split_limitations(["a", "b", "c"], ["no_runoff_not_safe", "disclaimer", "archived_forecast"])
    assert must == ["a", "c"] and rest == ["b"]


def test_selection_from_map_states():
    assert ui.selection_from_map({"last_clicked": {"lat": 32.22, "lng": 35.25}}) == \
        {"type": "point", "lon": 35.25, "lat": 32.22}
    drawn = {"last_active_drawing": {"geometry": BOX["geometry"]}, "last_clicked": {"lat": 32.22, "lng": 35.25}}
    assert ui.selection_from_map(drawn)["type"] == "polygon"
    assert ui.selection_from_map(drawn, ui.map_signature(drawn)) is None
    school = ui.schools_base().iloc[0]
    clicked = {"last_object_clicked": {"lat": school.geometry.y, "lng": school.geometry.x}}
    assert ui.selection_from_map(clicked) == {"type": "school", "school_id": school.school_id}


def test_csv_download_keeps_arabic():
    data = ui.csv_bytes(ui.table_frame({"columns": ["الاسم", "م"], "rows": [["مدرسة", 1]]}))
    assert data.startswith(b"\xef\xbb\xbf") and "مدرسة".encode() in data


TEST_ASSISTANT = "مساعد تجريبي (أدوات MCP بدون نموذج لغوي)"


def test_app_runs_and_answers():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120).run()
    assert not at.exception
    assert any("المصادر والشكر" in m.value for m in at.markdown)
    choice = at.sidebar.radio[0]
    if "المساعد الحقيقي" in choice.options:          # the real agent needs Ollama; this test checks the interface
        assert choice.value == "المساعد الحقيقي"     # the real agent is the default once it exists
        choice.set_value(TEST_ASSISTANT).run()
    at.session_state["selection"] = NABLUS_POINT
    at.chat_input[0].set_value("المدارس ضمن 500 م سيناريو 50 مم").run()
    assert not at.exception
    msgs = at.session_state["messages"]
    assert msgs[0]["selection"] == NABLUS_POINT and msgs[-1]["role"] == "assistant"
    assert msgs[-1]["response"]["_problems"] == []
    assert at.session_state["layers"] and "ليس توقعاً" in at.session_state["map_note"]
    assert any(b.label.startswith("⬇️") for b in at.get("download_button"))
