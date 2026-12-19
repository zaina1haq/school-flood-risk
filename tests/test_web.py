"""The website (web/): it computes nothing the tools do not compute the same way, and its API keeps the H9
response contract.

- the page's uniform-rain status rule (engines/model.js, data from web.data.map_data) gives the same status as
  point_query.cell_report, school by school (the function behind the assistant's school tools);
- the page's runoff equation (engines/model.js, run with Node) gives the same Q as src.runoff.scs_runoff;
- /api/forecast is mcp_server.data.rain_context("forecast"): tomorrow only, never an archived run in its place;
- the page shows the tools' own wording (point_query.STATUS_SHORT and FHI_CLASS_TEXT).
"""
import base64
import json
import shutil
import subprocess
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

pytestmark = pytest.mark.data
MODEL_JS = Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "engines" / "model.js"
SCENARIOS = [0, 0.5, 10, 18.5, 34.5, 45, 50, 77.5, 80, 100]


@pytest.fixture(scope="module")
def mapdata():
    from web import data as W
    return W.map_data()


def _page_status(mm, s):
    """The rule of SaylModel.status (engines/model.js), written once more in Python."""
    if s["s"] is None:
        return "insufficient_data"
    if mm > 0.2 * s["s"]:
        return "runoff_at_school"
    if s["cov"] == "insufficient":
        return "insufficient_data"
    if s["sn"] is not None and mm > 0.2 * s["sn"]:
        return "runoff_nearby"
    return "no_modelled_runoff"


def test_map_data_is_complete_and_valid_json(mapdata):
    from src import config
    json.dumps(mapdata, allow_nan=False)                     # no NaN reaches the page
    W, H = mapdata["W"], mapdata["H"]
    s16 = np.frombuffer(base64.b64decode(mapdata["S"]), dtype="<u2")
    cls = np.frombuffer(base64.b64decode(mapdata["cls"]), dtype="u1")
    assert s16.size == cls.size == W * H
    assert int((s16 != 65535).sum()) == mapdata["n_cells"]
    assert mapdata["ia_ratio"] == config.IA_RATIO == 0.2
    assert len(mapdata["schools"]) == 323
    assert len({s["id"] for s in mapdata["schools"]}) == 323
    for s in mapdata["schools"]:
        assert 0 <= s["r"] < H and 0 <= s["c"] < W
        assert s16[s["r"] * W + s["c"]] == s["s"]           # the school's S is the S of its cell on the map
        assert s["sn"] <= s["s"]                             # the school cell is part of its 500 m neighbourhood
        assert s["cov"] in ("ok", "partial", "insufficient")


def test_map_data_uses_the_tools_wording(mapdata):
    from mcp_server.tools.point_query import FHI_CLASS_TEXT, STATUS_SHORT
    assert {k: (v["en"], v["ar"]) for k, v in mapdata["text"]["status"].items()} == STATUS_SHORT
    assert {int(k): (v["en"], v["ar"]) for k, v in mapdata["text"]["fhi_class"].items()} == FHI_CLASS_TEXT


@pytest.mark.parametrize("mm", SCENARIOS)
def test_page_status_equals_the_school_tools(mapdata, mm):
    """Uniform rain: the page's rule gives exactly the status of point_query.cell_report (the school tools)."""
    from mcp_server import data as D
    from mcp_server.tools.point_query import cell_report
    ctx, err = D.rain_context("scenario", scenario_mm=float(mm))
    assert err is None
    sch = D.schools()
    tools = {s: x["runoff_status"] for s, x in zip(sch.school_id, cell_report(sch.row.to_numpy(int), sch.col.to_numpy(int), ctx))}
    page = {s["id"]: _page_status(mm, s) for s in mapdata["schools"]}
    assert page == tools


@pytest.mark.parametrize("mm", SCENARIOS)
def test_both_view_equals_the_school_tools(mapdata, mm):
    """The 'both' view (last box of Dr. Shadeed's sketch): runoff at the school cell AND FHI class High or Very high,
    from the tools' own status and class, with no threshold of its own."""
    from mcp_server import data as D
    from mcp_server.tools.point_query import cell_report
    ctx, err = D.rain_context("scenario", scenario_mm=float(mm))
    assert err is None
    sch = D.schools()
    rep = cell_report(sch.row.to_numpy(int), sch.col.to_numpy(int), ctx)
    tools = {s: x["runoff_status"] == "runoff_at_school" and x["fhi_class"] >= 4 for s, x in zip(sch.school_id, rep)}
    page = {s["id"]: _page_status(mm, s) == "runoff_at_school" and s["k"] >= 4 for s in mapdata["schools"]}
    assert page == tools
    if mm == 50:
        assert sum(page.values()) == 262                     # 185 Very high + 77 High


def test_page_javascript_both_view_equals_python(mapdata):
    sch = [{k: s[k] for k in ("id", "s", "sn", "cov", "k")} for s in mapdata["schools"]]
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});M.setRatio(0.2);const S={json.dumps(sch)};"
               f"console.log(JSON.stringify({json.dumps(SCENARIOS)}.map(r=>M.bothCounts(s=>M.status(r,s),S))))")
    for mm, c in zip(SCENARIOS, js):
        st = [(_page_status(mm, s), s["k"]) for s in sch]
        assert c["both"] == sum(1 for x, k in st if x == "runoff_at_school" and k >= 4)
        assert c["runoff_only"] == sum(1 for x, k in st if x == "runoff_at_school" and k < 4)
        assert c["hazard_only"] == sum(1 for x, k in st if x != "runoff_at_school" and k >= 4)
        assert sum(c.values()) == len(sch)


def _node(script: str):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed (only needed to run the page's JavaScript)")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(out.stdout)


def test_page_runoff_equation_equals_scs_runoff():
    from src.runoff import scs_runoff
    R = [0, 0.1, 1, 5, 9.9, 10, 10.1, 18, 33.8, 34, 50, 77.5, 100, 250]
    S = [0, 1, 5, 25, 44.8, 50, 90, 169.3, 254, 500]
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});M.setRatio(0.2);"
               f"console.log(JSON.stringify({json.dumps(R)}.map(r=>{json.dumps(S)}.map(s=>M.Q(r,s)))))")
    py = scs_runoff(np.array(R)[:, None], np.array(S)[None, :])
    assert np.array_equal(np.array(js), py)                  # same operations, so equal to the last bit


def test_page_javascript_status_equals_python(mapdata):
    sch = [{k: s[k] for k in ("id", "s", "sn", "cov")} for s in mapdata["schools"]]
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});M.setRatio(0.2);const S={json.dumps(sch)};"
               f"console.log(JSON.stringify({json.dumps(SCENARIOS)}.map(r=>[S.map(s=>M.status(r,s)),M.counts(r,S)])))")
    for mm, (statuses, counts) in zip(SCENARIOS, js):
        expected = [_page_status(mm, s) for s in sch]
        assert statuses == expected
        assert counts == {k: expected.count(k) for k in counts}


def _tomorrow_of_latest_run():
    from mcp_server import data as D
    runs = D.available_runs()["runs"]
    if not runs:
        pytest.skip("no forecast run on this machine")
    day = datetime.strptime(runs[-1][0].window_local_date, "%Y-%m-%d").date()
    return datetime.combine(day - timedelta(days=1), time(20, 0), ZoneInfo("Asia/Hebron"))


def test_forecast_is_tomorrows_and_matches_the_tools(mapdata):
    from mcp_server import data as D
    from mcp_server.tools.point_query import cell_report
    from web import data as W
    now = _tomorrow_of_latest_run()
    f = W.forecast_data(now=now)
    json.dumps(f, allow_nan=False)
    assert f["ok"] and f["is_tomorrow"] and f["freshness_status"] == "tomorrow"
    ctx, err = D.rain_context("forecast", now=now)
    assert err is None and f["run_id"] == ctx.technical["run_id"]
    sch = D.schools()
    rep = cell_report(sch.row.to_numpy(int), sch.col.to_numpy(int), ctx)
    assert {s: f["schools"][s]["status"] for s in sch.school_id} == {s: x["runoff_status"] for s, x in zip(sch.school_id, rep)}
    assert sum(f["counts"].values()) == 323
    q = np.frombuffer(base64.b64decode(f["Q100"]), dtype="<u2")
    assert q.size == mapdata["W"] * mapdata["H"]
    assert f["rain_min"] <= f["rain_max"]


def test_no_forecast_for_tomorrow_is_said_not_replaced():
    from web import data as W
    later = _tomorrow_of_latest_run() + timedelta(days=5)    # the newest run is now in the past
    f = W.forecast_data(now=later)
    json.dumps(f, allow_nan=False)
    assert f["ok"] is False and f["code"] == "no_forecast"
    assert f["text_ar"] and f["text_en"] and "schools" not in f


@pytest.fixture(scope="module")
def client():
    from starlette.testclient import TestClient
    from web.server import app
    return TestClient(app)


def test_pages_and_static_files(client):
    for url in ("/", "/app", "/static/js/home.js", "/static/js/app.js", "/static/js/engines/model.js",
                "/static/vendor/three.min.js", "/static/data/globe.json"):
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


def test_pages_do_not_claim_what_the_model_does_not_do():
    """Wording rules of docs/SCIENCE_SUMMARY.md section 3: runoff is not inundation, and there is no CI."""
    root = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    text = "\n".join(p.read_text(encoding="utf-8") for p in [root / "home.js", root / "app.js", root / "map3d.js"])
    text = text.replace("dangerouslySetInnerHTML", "")      # a Preact attribute, not a label
    for phrase in ("rain will reach", "water at the school", "stays dry", "Water at the school", "on every change",
                   "every morning", "next 24 hours", "Dry out", "danger", "Danger", "سيصلها", "ماء عند المدرسة", "جافة، لا جريان", "تُغمر"):
        assert phrase not in text, phrase


def test_website_is_arabic_and_gives_no_usage_instructions():
    """Both pages are Arabic, right to left; no sentence tells the visitor how to use the page (controls say what they do)."""
    static = Path(__file__).resolve().parents[1] / "web" / "static"
    for page in ("index.html", "app.html"):
        assert '<html lang="ar" dir="rtl">' in (static / page).read_text(encoding="utf-8"), page
    js = static / "js"
    text = "\n".join(p.read_text(encoding="utf-8") for p in [js / "home.js", js / "app.js", js / "map3d.js", js / "engines" / "soak.js"])
    for phrase in ("Drag", "drag me", "Move your mouse", "Scroll down", "Keep scrolling", "Hover", "click a school", "Press and hold",
                   "اسحب", "انقر", "حرّك", "مرّر", "اضغط", "اكتب سؤالك", "اكتب اسم",
                   # the pages speak to the visitor, not about the project's internals
                   "بأداة pytest", "(Ia)", "يحسب النموذج", "يبدأ النموذج", "مخطط د.", "بيانات المشروع"):
        assert phrase not in text, phrase
