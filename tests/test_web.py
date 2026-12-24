"""The website (web/): it computes nothing the tools do not compute the same way, and its API keeps the
interface response contract.

- the page's uniform-rain status rule (engines/model.js, data from web.data.map_data) gives the same status as
  point_query.cell_report, school by school (the function behind the assistant's school tools);
- the page's runoff equation (engines/model.js, run with Node) gives the same Q as src.runoff.scs_runoff;
- /api/forecast is mcp_server.data.rain_context("forecast"): tomorrow only, never an archived run in its place;
- the page shows the tools' own wording (point_query.STATUS_SHORT and FHI_CLASS_TEXT);
- missing data is never shown as zero: no S, no FHI, no Q in the forecast and no forecast at all give
  "Not enough data" (insufficient_data), as in the tools.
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
        assert c["hazard_only"] == sum(1 for x, k in st if x not in ("runoff_at_school", "insufficient_data") and k >= 4)
        assert c["insufficient"] == sum(1 for x, k in st if x == "insufficient_data" or not 1 <= k <= 5)
        assert sum(c.values()) == len(sch)


def test_page_javascript_never_turns_missing_data_into_zero():
    """No rain value, no S, no FHI class (0) or an unknown status: 'insufficient', never 'no runoff' or 'neither'."""
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});M.setRatio(0.2);const s={{s:100,sn:90,cov:'ok',k:5}};"
               "console.log(JSON.stringify([M.status(null,s),M.status(NaN,s),M.status(50,{s:null,sn:90,cov:'ok'}),"
               "M.status(50,{s:400,sn:null,cov:'insufficient'}),M.bothKind('runoff_at_school',0),M.bothKind(undefined,5),"
               "M.bothKind(null,4),M.bothKind('insufficient_data',5),M.bothKind('no_modelled_runoff',4),M.bothKind('runoff_at_school',4),"
               "M.bothCounts(function(){return null;},[s,s])]))")
    assert js[:4] == ["insufficient_data"] * 4
    assert js[4:8] == ["insufficient"] * 4
    assert js[8:10] == ["hazard_only", "both"]
    assert js[10] == {"both": 0, "runoff_only": 0, "hazard_only": 0, "neither": 0, "insufficient": 2}


def test_map_data_keeps_missing_s_and_fhi_as_no_data(monkeypatch):
    """A cell of the governorate without S stays on the map as S_NODATA (not 0, not dropped); without FHI its class
    is 0 ("No data"); a school there has s = None (insufficient_data) and class 0."""
    from mcp_server import data as D
    from web import data as W
    D.scenario_grids(0.0)                                    # cached with the real grids before the patch
    g = D.static_grids()
    sch = W.map_data()["schools"][0]
    w = W.window()
    r, c = sch["r"] + w["r0"], sch["c"] + w["c0"]
    fake = dict(g, S=g["S"].copy(), FHI=g["FHI"].copy(), FHI_class=g["FHI_class"].copy())
    fake["S"][r, c] = np.nan
    fake["FHI"][r, c] = np.nan
    fake["FHI_class"][r, c] = 0
    monkeypatch.setattr(W.D, "static_grids", lambda: fake)
    try:
        m = W.map_data.__wrapped__()
    finally:
        W.window.cache_clear()
    s16 = np.frombuffer(base64.b64decode(m["S"]), dtype="<u2").reshape(m["H"], m["W"])
    k8 = np.frombuffer(base64.b64decode(m["cls"]), dtype="u1").reshape(m["H"], m["W"])
    assert s16[sch["r"], sch["c"]] == W.S_NODATA and k8[sch["r"], sch["c"]] == 0
    assert m["n_cells"] == int((s16 != W.NODATA16).sum())
    one = m["schools"][0]
    assert one["s"] is None and one["ia"] is None and one["fhi"] is None and one["k"] == 0
    assert _page_status(50, one) == "insufficient_data"


def test_forecast_cell_without_q_is_no_data(monkeypatch):
    """A forecast cell without Q is 65535 in the page's grid (not 0) and its school gets the tools' insufficient_data."""
    import dataclasses
    from mcp_server import data as D
    from web import data as W
    now = _tomorrow_of_latest_run()
    ctx, err = D.rain_context("forecast", now=now)
    assert err is None
    sch = D.schools()
    r, c = int(sch.row.iloc[0]), int(sch.col.iloc[0])
    Q = ctx.Q.copy()
    Q[r, c] = np.nan
    monkeypatch.setattr(W.D, "rain_context", lambda *a, **k: (dataclasses.replace(ctx, Q=Q), None))
    f = W.forecast_data(now=now)
    one = f["schools"][sch.school_id.iloc[0]]
    assert one["status"] == "insufficient_data" and one["Q"] is None and one["nodata"] is True
    w = W.window()
    q = np.frombuffer(base64.b64decode(f["Q100"]), dtype="<u2").reshape(w["H"], w["W"])
    assert q[r - w["r0"], c - w["c0"]] == W.NODATA16
    assert f["counts"]["insufficient_data"] >= 1


def _node(script: str):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed (only needed to run the page's JavaScript)")
    out = subprocess.run([node, "-"], input=script, capture_output=True, text=True, timeout=60, check=True)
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


def test_schools_of_an_answer_reach_the_map_in_both_formats(client):
    """The map marks the schools of an answer. The real assistant's layers and table (assistant.compose, from a real tool
    result) name the id «رقم المدرسة»; the test assistant's layers name it school_id. The page must read both."""
    from assistant import compose
    from mcp_server.tools.schools_near import schools_near
    r = schools_near({"name": "بيتا"}, radius_m=2000, limit=100, rain_mode="scenario", scenario_mm=50)        # needs no published forecast
    assert r["ok"]
    layers, table = compose.layers(r), compose.table(r)
    feats = next(L for L in layers if L["kind"] == "schools")["geojson"]["features"]
    assert all("رقم المدرسة" in f["properties"] and "school_id" not in f["properties"] for f in feats)
    assert table["columns"][0] == "رقم المدرسة"
    expected = sorted(row[0] for row in table["rows"])
    assert len(expected) == 8
    test_layers = client.post("/api/ask", json={"messages": [{"role": "user", "content": "ما المدارس ضمن 2 كم من بيتا؟"}],
                                                "assistant": "test"}).json()["layers"]
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});"
               f"console.log(JSON.stringify([{json.dumps(layers)},{json.dumps(test_layers)},null,[{{}}]].map(M.schoolIds)))")
    assert sorted(js[0]) == sorted(js[1]) == expected
    assert js[2] == js[3] == []
    app = (MODEL_JS.parents[1] / "app.js").read_text(encoding="utf-8")
    assert "SaylModel.schoolIds(r.layers)" in app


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
    assert f["text_ar"] and f["text_en"] and "schools" not in f and "counts" not in f


def test_pages_show_no_result_without_a_forecast():
    """Without tomorrow's forecast the pages show 'not enough data' for every school, never 323 schools without runoff."""
    js = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    home, app = (js / "home.js").read_text(encoding="utf-8"), (js / "app.js").read_text(encoding="utf-8")
    for text in (home, app):
        assert "no_modelled_runoff: N," not in text and "no_modelled_runoff: NS," not in text
    assert "missing=${noFc}" in home and "missing=${!uniform && !fok}" in app
    assert "insufficient_data: NS" in app and "بيانات غير كافية، لأنه لا يتوفر توقع للغد" in home


def test_page_notes_on_missing_data_are_the_interfaces(mapdata):
    from app.components import WARNINGS_AR
    assert mapdata["text"]["warn"] == {k: WARNINGS_AR[k] for k in ("partial_nodata", "neighbourhood_partial_coverage")}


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


def test_no_effect_follows_the_cursor_and_no_button_pulses():
    static = Path(__file__).resolve().parents[1] / "web" / "static"
    text = "\n".join((static / p).read_text(encoding="utf-8") for p in ("js/home.js", "js/app.js", "js/engines/fx.js", "css/sayl.css"))
    for gone in ("data-magnetic", "data-tilt", "breathe", "@keyframes ring", "rings.push"):
        assert gone not in text, gone
    css = (static / "css" / "sayl.css").read_text(encoding="utf-8")
    assert ":hover{opacity" in css and ":active{opacity" in css and ":focus-visible{outline" in css


def test_new_conversation_clears_everything_and_drops_late_answers():
    app = (MODEL_JS.parents[1] / "app.js").read_text(encoding="utf-8")
    reset = app[app.index("    reset() {"):].split("\n")[0]
    for part in ("msgs: []", "context: null", "sel: null", "wi: 0", "busy: false", "mode: 'runoff'", "conv: this.state.conv + 1"):
        assert part in reset, part
    assert app.count("self.state.conv !== conv") == 1 and app.count("self.state.conv === conv") == 1 and "key=${s.conv}" in app
    assert "محادثة جديدة</button>" in app


def test_map_controls_and_page_scrolling():
    js = MODEL_JS.parents[1]
    engine, page = (js / "engines" / "sayl3d.js").read_text(encoding="utf-8"), (js / "map3d.js").read_text(encoding="utf-8")
    assert "if (!e.ctrlKey && !e.metaKey) return; e.preventDefault()" in engine     # the wheel alone scrolls the page
    assert "north: function" in engine and "home: function" in engine
    assert "canvas.addEventListener('contextmenu', onMenu)" in [x.split("//")[0].strip().rstrip(";") for x in engine.splitlines()]      # code, not a comment
    for label in ("الشمال للأعلى", "المحافظة كاملة", "منظر من الأعلى"):
        assert label in page, label


def test_maps_rest_when_nothing_changes():
    """The 3D map is drawn only after a change: nothing turns or falls forever, and a browser without graphics acceleration
    gets simpler drawing (no shadows, no edge smoothing) of the same cells."""
    js = MODEL_JS.parents[1]
    engine, loop = (js / "engines" / "sayl3d.js").read_text(encoding="utf-8"), (js / "engines" / "loop.js").read_text(encoding="utf-8")
    assert "autorotate" not in engine + (js / "map3d.js").read_text(encoding="utf-8") + (js / "app.js").read_text(encoding="utf-8") + (js / "home.js").read_text(encoding="utf-8")
    assert "if (rainOn && performance.now() < fallEnd)" in engine and "fallEnd = lite ? 0 : performance.now() + 2500" in engine
    assert "if (!dirty) { drawnAt = 0; return; }" in engine and engine.count("renderer.render(scene, camera)") == 1
    assert "shadowMap.enabled = !lite" in engine and "antialias: !lite" in engine and "basic render|swiftshader" in loop


def test_map_rain_is_the_rain_of_the_answer(client):
    """SaylModel.answerRain reads the amount the MCP tools calculated with, in the real format (assistant.compose) and the test one."""
    from assistant import compose
    from mcp_server.tools.school_tools import school_profile
    cases, expected = [], []
    for mm in (0, 37.5, 60, 150):
        r = school_profile("NBL-1145", rain_mode="scenario", scenario_mm=mm)
        assert r["ok"]
        cases.append([compose.forecast_facts([r]), [{"status": "ok", "arguments": {"scenario_mm": mm}}]])
        expected.append({"mode": "scenario", "mm": mm, "others": False})
    ask = client.post("/api/ask", json={"messages": [{"role": "user", "content": "شو وضع مدرسة NBL-1018 لو نزل 37.5 ملم؟"}], "assistant": "test"}).json()
    cases.append([ask["technical"], ask["trace"]]); expected.append({"mode": "scenario", "mm": 37.5, "others": False})
    cases.append([{"scenario": {"scenario_mm": 80}}, [{"status": "ok", "arguments": {"scenario_mm": v}} for v in (50, 80)]])
    expected.append({"mode": "scenario", "mm": 80, "others": True})
    cases.append([{"scenario": None, "forecast": {"forecast_day": "2026-12-20", "targets_tomorrow": True}}, []])
    expected.append({"mode": "forecast", "day": "2026-12-20", "tomorrow": True})
    cases.append([{"forecast": {"forecast_day": "2026-12-12", "targets_tomorrow": False}}, []])
    expected.append({"mode": "forecast", "day": "2026-12-12", "tomorrow": False})
    cases += [[{"scenario": None, "forecast": None}, []], [None, None], [{"scenario": {"scenario_mm": None}}, []]]
    expected += [None, None, None]
    js = _node(f"const M=require({json.dumps(str(MODEL_JS))});console.log(JSON.stringify({json.dumps(cases)}.map(c=>M.answerRain(c[0],c[1]))))")
    assert js == expected


def test_chart_holds_every_scenario(mapdata):
    """The chart of a school ends at 100 mm as the slider does, and grows for a larger scenario of the assistant, so that the
    scenario and its whole curve are always inside the drawing."""
    from src.runoff import scs_runoff
    rows = sorted({s["s"] for s in mapdata["schools"] if s["s"] is not None})
    rains = [0, 37.5, 100, 100.5, 150, 220, 500]
    got = _node(f"const M=require({json.dumps(str(MODEL_JS))});console.log(JSON.stringify({json.dumps(rains)}.map(R=>{json.dumps(rows)}.map(S=>M.chartAxes(R,S)))))")
    for R, axes in zip(rains, got):
        for S, a in zip(rows, axes):
            assert a["rain"] >= R and a["runoff"] >= float(scs_runoff(a["rain"], S)), (R, S, a)
            assert R > 100 or a == {"rain": 100, "runoff": 40}, (R, S, a)
    assert got[4][0]["rain"] == 150 and "وهو خارج هذا الرسم" not in (MODEL_JS.parents[1] / "app.js").read_text(encoding="utf-8")


def test_rain_slider_never_moves_while_it_is_dragged():
    """The slider has a row of its own with fixed neighbours; the counts stand in a grid below it, whatever their values."""
    app = (MODEL_JS.parents[1] / "app.js").read_text(encoding="utf-8")
    card = app[app.index('<label for="wi"'):app.index("${(beyond || s.rainNote) &&")]
    row, counts = card.split("\n  </div>\n")
    assert "flex:1 1 0" in row and "flex:0 0 130px;white-space:nowrap" in row and "cnt." not in row and "bc." not in row
    assert counts.count("display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr))") == 2 and "flex-wrap" not in card


def test_scenario_above_the_slider_equals_the_tools(mapdata):
    """150 mm: the page's statuses and counts are the tools' own, not those of 100 mm."""
    from mcp_server import data as D
    from mcp_server.tools.point_query import cell_report
    for mm in (37.5, 150):
        ctx, err = D.rain_context("scenario", scenario_mm=mm)
        assert err is None
        sch = D.schools()
        tools = [x["runoff_status"] for x in cell_report(sch.row.to_numpy(int), sch.col.to_numpy(int), ctx)]
        slim = [{k: s[k] for k in ("id", "s", "sn", "cov")} for s in mapdata["schools"]]
        assert _node(f"const M=require({json.dumps(str(MODEL_JS))});console.log(JSON.stringify({json.dumps(slim)}.map(s=>M.status({mm},s))))") == tools


def test_street_map_position_equals_pyproj(mapdata):
    """The page places the cells on the street map with a cubic fit: compared with pyproj at every grid corner and school."""
    from pyproj import Transformer
    from src import config
    from web import data as W
    w, geo, (H, n) = W.window(), mapdata["geo"], (mapdata["H"], mapdata["W"])
    r, c = np.mgrid[0:H + 1, 0:n + 1]
    x, y = w["transform"] @ (c.ravel() + w["c0"], r.ravel() + w["r0"])
    X, Y = Transformer.from_crs(config.CRS, "EPSG:3857", always_xy=True).transform(x, y)
    js = _node(f"const F=require({json.dumps(str(MODEL_JS.parent / 'sayl2d.js'))}),g={json.dumps(geo)},o=[];"
               f"for(let r=0;r<={H};r++)for(let c=0;c<={n};c++)o.push(F.metres(g,{n},{H},c,r));console.log(JSON.stringify(o))")
    js = np.array(js)
    assert np.hypot(js[:, 0] - X, js[:, 1] - Y).max() < 0.5                   # metres; a cell is 100 m
    back = Transformer.from_crs("EPSG:4326", config.CRS, always_xy=True)       # every school point lies in its own cell
    for s in mapdata["schools"]:
        col, row = ~w["transform"] @ back.transform(s["lon"], s["lat"])
        assert abs(col - w["c0"] - s["c"] - 0.5) <= 0.502 and abs(row - w["r0"] - s["r"] - 0.5) <= 0.502, s["id"]


def test_street_map_cells_lie_inside_the_published_boundary(mapdata):
    """Independent of the project's grid: the cell centres the page draws, in longitude and latitude, against the COD-AB
    boundary in its original EPSG:4326 coordinates."""
    import geopandas as gpd
    import shapely
    from src import config
    H, n, geo = mapdata["H"], mapdata["W"], mapdata["geo"]
    s16 = np.frombuffer(base64.b64decode(mapdata["S"]), dtype="<u2").reshape(H, n)
    r, c = np.mgrid[0:H, 0:n]
    u, v = (c.ravel() + 0.5) / n, (r.ravel() + 0.5) / H
    b = np.stack([np.ones_like(u), u, v, u * u, u * v, v * v, u ** 3, u * u * v, u * v * v, v ** 3], axis=1)
    R = 6378137.0
    lon, lat = np.degrees(b @ geo["x"] / R), np.degrees(2 * np.arctan(np.exp(b @ geo["y"] / R)) - np.pi / 2)
    g = gpd.read_file(config.BOUNDARIES_ADM2_PATH)
    assert g.crs.to_epsg() == 4326
    poly = g.loc[g.adm2_pcode == config.NABLUS_ADM2_PCODE, "geometry"].iloc[0]
    different = int((shapely.contains_xy(poly, lon, lat) != (s16.ravel() != 65535)).sum())
    assert different <= 10, different                        # centres within about a metre of the edge, of 60,507 cells


def test_street_map_cells_are_drawn_as_rectangles_in_their_place(mapdata):
    """One rectangle per cell (a single path of 60,507 cells froze the page). A rectangle uses the cell's own corner and the two
    next ones; the fourth corner then differs by less than 2 m, far below the 100 m of a cell."""
    flat = (MODEL_JS.parent / "sayl2d.js").read_text(encoding="utf-8")
    assert "g.fillRect(x, y, x2 - x, y2 - y)" in flat and "g.beginPath()" not in flat and "'moveend resize'" in flat
    geo, W, H = mapdata["geo"], mapdata["W"], mapdata["H"]
    off = _node(f"const F=require({json.dumps(str(MODEL_JS.parent / 'sayl2d.js'))}),g={json.dumps(geo)};let m=0;"
                f"for(let r=0;r<{H};r+=7)for(let c=0;c<{W};c+=7){{const p=(a,b)=>F.metres(g,{W},{H},a,b),R=p(c+1,r),D=p(c,r+1),E=p(c+1,r+1);"
                "m=Math.max(m,Math.hypot(E[0]-R[0],E[1]-D[1]))}console.log(JSON.stringify(m))")
    assert off < 2.5, off


def test_street_map_shows_the_same_layers_as_the_3d_map():
    js = MODEL_JS.parent
    flat, solid, page = (js / "sayl2d.js").read_text(encoding="utf-8"), (js / "sayl3d.js").read_text(encoding="utf-8"), (js.parent / "map3d.js").read_text(encoding="utf-8")
    for h in ("c4ccd8", "b42318", "f1e4c8", "b692f6", "d3dfec", "a9c2e0", "f6d77a", "f5ab63", "e5352b", "7f56d9", "ef8a3b", "0b0d12"):
        assert h in solid.lower() and h in flat.lower(), h
    got = _node(f"const F=require({json.dumps(str(js / 'sayl2d.js'))});console.log(JSON.stringify([F.colour('runoff',0,5),F.colour('runoff',NaN,5),"
                "F.colour('runoff',45,1),F.colour('runoff',200,1),F.colour('hazard',0,0),F.colour('hazard',0,5),F.colour('both',1,4),F.colour('both',0,4),"
                "F.colour('both',1,3),F.colour('both',0,3),F.colour('both',1,0),F.pin('runoff',-1,5),F.pin('both',2,4),F.pin('both',2,0)]))")
    assert got == ["#C4CCD8", "#B692F6", "#0A237F", "#0A237F", "#B692F6", "#E5352B", "#B42318", "#F1E4C8", "#9DB7FF", "#C4CCD8", "#B692F6", "#7F56D9", "#B42318", "#7F56D9"]
    assert "openstreetmap.org/copyright" in flat and "تعذّر تحميل الشوارع" in page and "خريطة الشوارع" in page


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
                   "every morning", "next 24 hours", "Dry out", "danger", "Danger", "سيصلها", "ماء عند المدرسة", "جافة، لا جريان", "تُغمر",
                   # results are "computed surface runoff" and "high flood susceptibility"
                   "خطر مرتفع", "الخطر المرتفع", "يجري", "تجري",
                   # no count of automated tests on the pages: it changes with every commit
                   "1,630", "فحصًا آليًا",
                   # no names on the pages
                   "بسملة", "زينة", "Basmala", "Zaina"):
        assert phrase not in text, phrase


def test_initial_abstraction_is_not_called_absorption():
    """The rain needed before runoff starts (Ia) is infiltration, interception and surface storage, not absorption only."""
    js = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    home, app = (js / "home.js").read_text(encoding="utf-8"), (js / "app.js").read_text(encoding="utf-8")
    for phrase in ("تمتص", "يمتص", "تحتفظ بالمطر كله", "تحتمل الأرض"):
        assert phrase not in home + app, phrase
    assert "ما كمية الأمطار اللازمة قبل بدء الجريان السطحي المحسوب عند كل مدرسة؟" in app
    for text in (home, app):
        assert "الفاقد الأولي قبل بدء الجريان (Ia)" in text
    assert "يتسرّب في التربة" in home and "يعلق بالنبات" in home and "الحفر الصغيرة" in home
    assert "تسرب المياه إلى التربة، واحتجازها على النباتات، وتجمعها في المنخفضات الصغيرة" in app


def test_home_page_has_no_checks_section_and_the_records_keep_the_figures(mapdata):
    """The checks with QGIS and PostGIS are described in the documents only. The menu has no link without a target, and
    the pages still say that the combined result was not compared with historical floods."""
    root = Path(__file__).resolve().parents[1]
    home = (root / "web" / "static" / "js" / "home.js").read_text(encoding="utf-8")
    assert "كيف تحق" not in home and 'id="numbers"' not in home
    import re
    links = re.findall(r'href="#([\w-]+)"', home)
    assert links and all(f'id="{x}"' in home for x in links), links
    for name in ("home.js", "map3d.js"):                   # on the assistant page: the legend of the combined map (map3d.js)
        assert "بمقارنتها بأرصاد فيضانات تاريخية" in (root / "web" / "static" / "js" / name).read_text(encoding="utf-8"), name
    page, record = ((root / "docs" / x).read_text(encoding="utf-8") for x in ("WEBSITE.md", "QGIS_VALIDATION.md"))
    n = len(mapdata["schools"])
    for a in (f"{n * n:,}", f"{n * (n - 1) // 2:,}", "8,221", "8,165", "250"):
        assert a in page, a
    for a in ("562,026", "563,470", "6.566", "1,073", "1,574", "501", "621", "638"):
        assert a in record, a


def test_red_is_explained_as_a_first_screening_not_a_warning():
    """Where red is shown: Q > 0 with FHI High or Very high, for a first screening, not a flood warning; the side panel
    labels tomorrow's forecast and the scenario separately."""
    js = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    for name in ("home.js", "app.js", "map3d.js"):
        text = (js / name).read_text(encoding="utf-8")
        assert "(\\u2066Q\\u00a0>\\u00a00\\u2069)" in text and "مرتفعة جدًا" in text, name     # "Q > 0", kept left to right
        assert "وليس إنذار فيضان" in text, name
    for name in ("home.js", "map3d.js"):                   # the sentence word for word; in the legend, not in app.js
        assert "ولم يُتحقَّق من هذه النتيجة المركّبة بمقارنتها بأرصاد فيضانات تاريخية." in (js / name).read_text(encoding="utf-8"), name
    app = (js / "app.js").read_text(encoding="utf-8")
    assert "badge(TOMORROW, 'توقع الغد')" in app and "badge(SCENARIO, 'سيناريو افتراضي، ليس توقعًا')" in app


def test_assistant_page_wording():
    """The final wording of the assistant page. Page texts only: the labels of the tools, which the assistant
    reads, are unchanged, and the legend (one for the 3D map and the street map) has its own words."""
    from mcp_server.tools.point_query import STATUS_SHORT
    js = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    app, legend = (js / "app.js").read_text(encoding="utf-8"), (js / "map3d.js").read_text(encoding="utf-8")
    for s in ("لا جريان سطحي محسوب في مواقع المدارس أو ضمن 500 متر منها", "fc.rain_min === fc.rain_max ? fc.rain_min :",
              "أقل كمية لبدء الجريان المحسوب في خلايا المدارس: أكثر من ${fc.lowest_threshold} مم",
              "النتائج تساعد في تحديد المدارس التي تحتاج إلى مزيد من الدراسة، ولا تمثل توقعًا مباشرًا لحدوث الفيضان أو وصول المياه إلى المدرسة.",
              "سَيل أداة للفحص الأولي، وليس نظام إنذار للفيضانات. عدم وجود جريان محسوب لا يضمن السلامة.",
              ">الجريان السطحي المحسوب</button>", ">مؤشر خطر الفيضان (FHI)</button>", ">الاثنان معًا</button>"):
        assert s in app, s
    for which in ("bcF", "bcS"):                           # tomorrow and the scenario
        assert "مدارس تجمع بين الجريان المحسوب والقابلية المرتفعة أو المرتفعة جدًا للفيضان: ${" + which + ".both}" in app, which
    for s in ("مؤشرات مواقع المدارس:", "'جريان محسوب في خلية المدرسة'", "'جريان محسوب بالقرب من المدرسة (ضمن 500 م) فقط'",
              "'لا جريان محسوب عند المدرسة أو ضمن 500 م منها'"):
        assert s in legend, s
    assert "دبابيس" not in app + legend
    assert [v[1] for v in STATUS_SHORT.values()] == ["جريان محسوب هنا", "جريان محسوب بالقرب (ضمن 500 م)",
                                                     "لا جريان محسوب ضمن 500 م (ليس ضمانًا للسلامة)", "بيانات غير كافية"]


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
                   "بأداة pytest", "يحسب النموذج", "يبدأ النموذج", "مخطط د.", "بيانات المشروع"):
        assert phrase not in text, phrase


def test_result_tables_are_shown_in_sections_and_the_csv_keeps_every_column():
    """A school result: FHI and runoff in two blocks with their own title; the page reads the sections from the first column of the interface table."""
    from assistant.compose import table
    t = table({"tool": "school_profile", "ok": True, "simple": {"school_id": "NBL-1001", "name_ar": "مدرسة", "rain_source": {"label_ar": "سيناريو 80 مم"},
               "part1_static_susceptibility": {"fhi": 5.2, "fhi_class": 4, "class_ar": "مرتفعة"},
               "part2_modelled_runoff": {"status": "runoff_at_school", "rain_mm": 80, "soil_holds_first_mm": 18, "runoff_mm": 25.289}}})
    assert t["columns"] == ["القسم", "البند", "القيمة", "الوحدة"]
    assert list(dict.fromkeys(r[0] for r in t["rows"])) == ["الجزء 1: القابلية العامة للفيضان", "الجزء 2: سيناريو 80 مم"]
    app = (Path(__file__).resolve().parents[1] / "web" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "t.columns.join() !== '" + ",".join(t["columns"]) + "'" in app and "encodeURIComponent('\\ufeff' + csv(t))" in app
    assert "var rows = [t.columns].concat(t.rows || [])" in app


def test_the_rain_slider_keeps_the_layer_of_the_map():
    """Moving the slider changes the rain and never the layer: FHI stays FHI. Both maps get the same layer and rain from the page."""
    js = Path(__file__).resolve().parents[1] / "web" / "static" / "js"
    app = (js / "app.js").read_text(encoding="utf-8")
    slider = app[app.index('<input id="wi"'):].split("/>")[0]
    assert "onInput" in slider and "wi:" in slider and "mode" not in slider
    map3d = (js / "map3d.js").read_text(encoding="utf-8")
    assert "this.map.set(this.opts())" in map3d and "this.flat.set(this.opts())" in map3d
