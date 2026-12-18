"""The website (web/): its data agree with the screening code, and its API keeps the H9 response contract."""
import base64
import json

import numpy as np
import pytest

pytestmark = pytest.mark.data


@pytest.fixture(scope="module")
def mapdata():
    from web import data as W
    return W.map_data()


def test_map_data_is_complete_and_valid_json(mapdata):
    json.dumps(mapdata, allow_nan=False)                     # no NaN reaches the page
    W, H = mapdata["W"], mapdata["H"]
    s10 = np.frombuffer(base64.b64decode(mapdata["S10"]), dtype="<u2")
    cls = np.frombuffer(base64.b64decode(mapdata["cls"]), dtype="u1")
    assert s10.size == cls.size == W * H
    assert int((s10 != 65535).sum()) == mapdata["n_cells"]
    assert len(mapdata["schools"]) == 323
    assert len({s["id"] for s in mapdata["schools"]}) == 323
    for s in mapdata["schools"]:
        assert 0 <= s["r"] < H and 0 <= s["c"] < W
        assert s10[s["r"] * W + s["c"]] != 65535          # every school stands on a valid cell
        assert s["ian"] <= s["ia"]                          # the school cell is part of its 500 m neighbourhood


@pytest.mark.parametrize("mm", [10, 18.5, 34.5, 45, 50, 77.5, 80])
def test_thresholds_give_the_screening_status(mapdata, mm):
    """Uniform rain: the page's thresholds must give exactly the runoff_status of src.schools (T13)."""
    from mcp_server import data as D
    from src.schools import screening_table
    g = D.static_grids()
    R, Q = D.scenario_grids(float(mm))
    t = screening_table(D.schools(), R, g["S"], Q, g["FHI"], run="test")
    model = dict(zip(t.school_id, t.runoff_status))
    page = {s["id"]: "runoff_at_school" if mm > s["ia"] else "runoff_nearby" if mm > s["ian"] else "no_modelled_runoff"
            for s in mapdata["schools"]}
    assert page == model


def test_forecast_data_matches_the_window(mapdata):
    from web import data as W
    f = W.forecast_data()
    json.dumps(f, allow_nan=False)
    if not f["ok"]:
        pytest.skip("no forecast run on this machine")
    r10 = np.frombuffer(base64.b64decode(f["R10"]), dtype="<u2")
    assert r10.size == mapdata["W"] * mapdata["H"]
    assert sum(f["counts"].values()) == 323
    assert set(f["status"]) == {s["id"] for s in mapdata["schools"]}
    assert f["rain_min"] <= f["rain_max"]


@pytest.fixture(scope="module")
def client():
    from starlette.testclient import TestClient
    from web.server import app
    return TestClient(app)


def test_pages_and_static_files(client):
    for url in ("/", "/app", "/static/js/home.js", "/static/js/app.js", "/static/vendor/three.min.js", "/static/data/globe.json"):
        assert client.get(url).status_code == 200, url
    assert client.get("/api/status").json()["test"] is True


def test_ask_returns_the_contract(client):
    from app.contract import empty_response
    r = client.post("/api/ask", json={"messages": [{"role": "user", "content": "ما المدارس ضمن 2 كم من بيتا؟"}],
                                      "assistant": "test"}).json()
    assert set(empty_response()) <= set(r)
    assert r["assistant"] == "test" and r["problems"] == []
    ids = [f["properties"]["school_id"] for L in r["layers"] for f in L["geojson"]["features"]
           if f["properties"].get("school_id")]
    assert len(ids) == 8                                     # the 8 schools within 2 km of Beita
    assert {"badge", "must", "rest", "notes", "steps"} <= set(r["display"])


def test_ask_rejects_bad_input(client):
    assert client.post("/api/ask", content=b"not json").status_code == 400
    assert client.post("/api/ask", json={"messages": []}).status_code == 400
    assert client.post("/api/ask", json={"messages": [{"role": "assistant", "content": "x"}]}).status_code == 400
