"""Step 9.2 / H9: the interface contract, the mock assistant and the Streamlit app (headless)."""
from pathlib import Path

import pytest

from app import components as ui
from app.contract import RESPONSE_KEYS, empty_response, normalize_response, validate_response
from app.mock_agent import MOCK_NOTE, answer

ROOT = Path(__file__).resolve().parents[1]
NABLUS_POINT = {"type": "point", "lon": 35.2544, "lat": 32.2211}
BOX = {"type": "polygon", "geometry": {"type": "Polygon", "coordinates": [
    [[35.24, 32.21], [35.27, 32.21], [35.27, 32.23], [35.24, 32.23], [35.24, 32.21]]]}}


def ask(text, selection=None, context=None):
    return answer([{"role": "user", "content": text}], selection, context)


# ------------------------------------------------------------------ contract

def test_empty_response_is_valid():
    assert validate_response(empty_response("نص")) == []
    assert set(empty_response()) == set(RESPONSE_KEYS)


def test_validate_catches_bad_responses():
    bad = empty_response("نص")
    bad["status"] = "maybe"
    bad["layers"] = [{"kind": "schools", "geojson": {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [174000.0, 182000.0]}, "properties": {}}]}}]
    bad["table"] = {"columns": ["a", "b"], "rows": [[1]]}
    problems = " | ".join(validate_response(bad))
    assert "status" in problems and "EPSG:4326" in problems and "one value per column" in problems


def test_normalize_accepts_plan_key_names():
    r = normalize_response({"answer_text": "مرحبا", "map_layers": [], "table": None, "tool_trace": []})
    assert r["text"] == "مرحبا" and validate_response(r) == []
    assert normalize_response(None)["status"] == "error"


# ------------------------------------------------------------------ mock assistant (real data)

def test_point_selection_reaches_the_agent():
    r = ask("شو في هون؟", NABLUS_POINT)
    assert validate_response(r) == []
    assert [t["tool"] for t in r["trace"]] == ["resolve_study_area", "point_query", "schools_near"]
    assert r["context"]["radius_m"] == 500 and r["table"]["rows"]
    assert {layer["kind"] for layer in r["layers"]} >= {"points", "study_area", "schools"}
    assert MOCK_NOTE in r["text"]


def test_follow_up_changes_the_radius():
    first = ask("شو في هون؟", NABLUS_POINT)
    second = ask("غيّر إلى 800 م", context=first["context"])
    assert second["context"]["radius_m"] == 800
    assert len(second["table"]["rows"]) >= len(first["table"]["rows"])


def test_polygon_selection_reaches_the_agent():
    r = ask("كم مدرسة هنا؟", BOX)
    assert validate_response(r) == []
    assert r["table"]["columns"][0] == "الفئة"
    pct = sum(row[-1] for row in r["table"]["rows"])
    assert pct == pytest.approx(100, abs=0.3)


def test_typed_place_uses_pcbs_locality():
    r = ask("المدارس في بيتا")
    assert validate_response(r) == [] and "بيتا" in r["text"]
    assert any(s["title"].startswith("PCBS") for s in r["sources"])


def test_outside_coverage_and_clarify():
    r = ask("x", {"type": "point", "lon": 34.0, "lat": 31.0})
    assert "خارج نطاق التغطية" in r["text"] and validate_response(r) == []
    c = ask("مرحبا")
    assert c["status"] == "clarify" and c["options"] and validate_response(c) == []


def test_school_and_pcbs_answers():
    s = ask("NBL-1001")
    assert "NBL-1001" in s["text"] and validate_response(s) == []
    p = ask("سكان حوارة")
    assert p["table"]["rows"][0][3] > 0 and validate_response(p) == []


# ------------------------------------------------------------------ components

def test_map_draws_response_layers_and_selection():
    r = ask("المدارس في بيتا")
    html = ui.build_map(selection=NABLUS_POINT, layers=r["layers"]).get_root().render()
    assert "بيتا" in html and "leaflet.draw" in html.lower() and "OpenStreetMap" in html


def test_selection_from_map_states():
    assert ui.selection_from_map({"last_clicked": {"lat": 32.22, "lng": 35.25}}) == \
        {"type": "point", "lon": 35.25, "lat": 32.22}
    drawn = {"last_active_drawing": {"geometry": BOX["geometry"]}, "last_clicked": {"lat": 32.22, "lng": 35.25}}
    assert ui.selection_from_map(drawn)["type"] == "polygon"
    assert ui.selection_from_map(drawn, ui.map_signature(drawn)) is None          # already handled
    school = ui.schools_base().iloc[0]
    clicked = {"last_object_clicked": {"lat": school.geometry.y, "lng": school.geometry.x}}
    assert ui.selection_from_map(clicked) == {"type": "school", "school_id": school.school_id}


def test_csv_download_keeps_arabic():
    df = ui.table_frame({"columns": ["الاسم", "م"], "rows": [["مدرسة", 1]]})
    data = ui.csv_bytes(df)
    assert data.startswith(b"\xef\xbb\xbf") and "مدرسة".encode() in data


# ------------------------------------------------------------------ the app itself (headless)

def test_app_runs_and_answers():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120).run()
    assert not at.exception
    assert any("المصادر والشكر" in m.value for m in at.markdown)                 # credits visible
    at.session_state["selection"] = NABLUS_POINT
    at.chat_input[0].set_value("شو في هون؟").run()
    assert not at.exception
    msgs = at.session_state["messages"]
    assert msgs[0]["selection"] == NABLUS_POINT and msgs[-1]["role"] == "assistant"
    assert at.session_state["layers"] and len(at.dataframe) >= 2                  # map layers, table + trace
    assert any(b.label.startswith("⬇️") for b in at.get("download_button"))
