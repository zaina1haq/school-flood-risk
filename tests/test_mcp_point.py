"""Tests for MCP Part A step A4: `point_query`.

References (QGIS §5.1 / Step 5.1 hand check): NBL-1145 cell (365, 356), FHI 6.99 class 5, S 90,
Ia 18, R (12 Dec forecast) 0.9 mm, Q at 80 mm 25.289 mm. NBL-1024 6.49 / 5 / 90 / R 0.4;
NBL-1257 5.55 / 4 / 171 / 0.2; NBL-1001 5.37 / 4 / 171 / 0.4.
The whole screening tables of Step 5.1 (results/school_screening_nablus_*.csv) are reproduced.
"""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from src import config
from src.grid import cell_center
from mcp_server import data
from mcp_server.areas import to_wgs84
from mcp_server.tools.point_query import cell_report, point_query

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]
ON_11_DEC = datetime(2026, 12, 11, 15, tzinfo=timezone.utc)          # tomorrow = 12 Dec
ON_14_DEC = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)           # no run for 15 Dec
HAVE_RUN12 = (config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif").exists()
needs_run12 = pytest.mark.skipif(not HAVE_RUN12, reason="12 Dec forecast run not on this machine")


@pytest.fixture(autouse=True)
def _fresh():
    data.clear_caches()


@needs_run12
def test_nbl1145_forecast_matches_qgis():
    r = point_query({"name": "NBL-1145"}, now=ON_11_DEC)
    assert r["ok"], r
    t, s = r["technical"], r["simple"]
    assert (t["row"], t["col"]) == (365, 356)
    assert (t["cell_centre_x"], t["cell_centre_y"]) == (174211.0, 180788.375)
    # F07 (15 Dec): technical values are the exact stored values; compare at the QGIS precision
    assert (t["fhi"], t["fhi_class"]) == (6.99, 5)
    assert (t["S_mm"], t["Ia_mm"], t["R_mm"]) == pytest.approx((90.0, 18.0, 0.9), abs=1e-6)
    assert t["Q_mm"] == 0.0 and t["runoff_status"] == "no_modelled_runoff"
    assert s["static_susceptibility"]["class_en"] == "Very high"
    assert s["rain_source"]["is_tomorrow"] is True and s["rain_source"]["forecast_day"] == "2026-12-12"
    assert "does NOT guarantee safety" in s["modelled_runoff"]["explanation_en"]
    assert s["governorate_en"] == "Nablus"


def test_nbl1145_scenario_80mm_matches_qgis():
    r = point_query({"place_id": "sch:12111217"}, rain_mode="scenario", scenario_mm=80)
    t = r["technical"]
    assert t["R_mm"] == 80.0 and round(t["Q_mm"], 3) == 25.289 and t["runoff_status"] == "runoff_at_school"
    assert t["Q_mm"] == pytest.approx(25.289474, abs=1e-5)              # full precision kept (F07)
    assert r["simple"]["modelled_runoff"]["runoff_mm"] == 25.289
    assert t["i2_250"]["window_cells"] == 21 and t["i2_500"]["valid_cells"] == 81
    assert t["i2_500"]["Q_max_mm"] >= t["Q_mm"]
    assert r["simple"]["rain_source"]["is_forecast"] is False
    assert "scenario_hypothetical" in [l["key"] for l in r["limitations"]]
    assert "rain_9km" not in [l["key"] for l in r["limitations"]]     # forecast limitations not mixed in


@needs_run12
@pytest.mark.parametrize("sid, fhi, cls, S, R", [
    ("NBL-1024", 6.49, 5, 90.0, 0.4), ("NBL-1257", 5.55, 4, 171.0, 0.2), ("NBL-1001", 5.37, 4, 171.0, 0.4),
])
def test_hand_checked_schools(sid, fhi, cls, S, R):
    t = point_query({"name": sid}, now=ON_11_DEC)["technical"]
    assert (t["fhi"], t["fhi_class"]) == (fhi, cls)
    assert (t["S_mm"], t["R_mm"]) == pytest.approx((S, R), abs=1e-6)     # exact float32 values (F07)


@pytest.mark.parametrize("csv, ctx_kwargs", [
    ("school_screening_nablus_TEST_uniform80.csv", dict(rain_mode="scenario", scenario_mm=80)),
    ("school_screening_nablus_ecmwf_ifs_2026121106_for20261212.csv", dict(forecast_date="2026-12-12")),
])
def test_reproduces_step_5_1_screening_tables(csv, ctx_kwargs):
    path = config.RESULTS / csv
    if not path.exists():
        pytest.skip(f"{csv} not on this machine")
    ref = pd.read_csv(path)
    ctx, err = data.rain_context(**ctx_kwargs)
    if err:
        pytest.skip(err[1])
    reps = cell_report(ref.row.values, ref.col.values, ctx)
    got = pd.DataFrame([{"fhi": x["fhi"], "fhi_class": x["fhi_class"], "S_mm": x["S_mm"], "R_mm": x["R_mm"],
                         "Q_mm": x["Q_mm"], "Q_mean_500": x["i2_500"]["Q_mean_mm"],
                         "pct_runoff_250": x["i2_250"]["pct_cells_with_runoff"],
                         "coverage_500": x["i2_500"]["coverage_status"]} for x in reps])
    assert len(got) == 323
    np.testing.assert_allclose(got.fhi, ref.fhi, atol=1e-9)
    assert (got.fhi_class.values == ref.fhi_class.values).all()
    np.testing.assert_allclose(got.S_mm, ref.S_mm, atol=1e-3)
    np.testing.assert_allclose(got.R_mm, ref.R_mm, atol=1e-3)
    np.testing.assert_allclose(got.Q_mm, ref.Q_mm, atol=1e-3)
    np.testing.assert_allclose(got.Q_mean_500.astype(float), ref.Q_mean_500, atol=1e-3, equal_nan=True)
    np.testing.assert_allclose(got.pct_runoff_250.astype(float), ref.pct_runoff_250, atol=0.06, equal_nan=True)
    assert (got.coverage_500.values == ref.coverage_500.values).all()


def test_lat_lon_of_school_gives_same_cell():
    lon, lat = to_wgs84(174211.0 + 10, 180788.375 - 10)             # 14 m from the centre, same cell
    r = point_query({"lat": lat, "lon": lon}, rain_mode="scenario", scenario_mm=80)
    assert r["ok"] and (r["technical"]["row"], r["technical"]["col"]) == (365, 356)
    assert r["technical"]["place"] is None
    assert r["query"]["location_normalized"]["lat"] == pytest.approx(lat)


def test_no_combined_score_anywhere():
    r = point_query({"place_id": "sch:12111217"}, rain_mode="scenario", scenario_mm=80)
    keys = set()

    def walk(v):
        if isinstance(v, dict):
            keys.update(k.lower() for k in v)
            [walk(x) for x in v.values()]
        elif isinstance(v, list):
            [walk(x) for x in v]
    walk(r)
    for k in keys:                                               # no field is a score, probability or safety class
        assert not any(w in k for w in ("risk", "score", "probab", "safe", "hazard_level", "combined")), k
    assert set(r["simple"]) >= {"static_susceptibility", "modelled_runoff"}


def test_no_forecast_for_tomorrow_is_explicit():
    r = point_query({"place_id": "sch:12111217"}, now=ON_14_DEC)
    if HAVE_RUN12:
        assert r["ok"] is False and r["error"]["code"] == "no_forecast"
        # the latest run on disk is described, never substituted: it is not a forecast for 15 Dec
        # (16 Dec: a real Step 8.2 refresh can add newer runs, so the exact day is not fixed here)
        latest = r["error"]["details"]["latest_available"]
        assert latest["forecast_day"] != "2026-12-15" and latest["freshness_status"] in ("past", "today", "later")


@needs_run12
def test_archived_forecast_only_on_request_and_labelled():
    r = point_query({"place_id": "sch:12111217"}, forecast_date="2026-12-12", now=ON_14_DEC)
    assert r["ok"] and "forecast_archived" in r["warnings"]
    assert "archived_forecast" in [l["key"] for l in r["limitations"]]
    assert r["simple"]["rain_source"]["is_tomorrow"] is False
    assert "ARCHIVED" in r["simple"]["rain_source"]["label_en"]


@pytest.mark.parametrize("loc, code", [
    ({"lat": 48.85, "lon": 2.35}, "outside_coverage"),                 # Paris
    ({"lat": 31.5, "lon": 34.45}, "outside_coverage"),                 # Gaza (outside the grid)
    ({"name": "Nablus"}, "ambiguous_place"),
    ({"name": "Naplus"}, "ambiguous_place"),
    ({"name": "Xqzzyville"}, "unknown_place"),
    ({"place_id": "gov:PSE.001.004"}, "invalid_input"),               # an area, not a point
    ({"place_id": "loc:502680"}, "data_unavailable"),                 # بيت عنون: no verified location (F08)
    ({"lat": "north", "lon": 35.2}, "invalid_input"),
    ({}, "invalid_input"),
    ("Nablus", "invalid_input"),
])
def test_location_errors(loc, code):
    r = point_query(loc, rain_mode="scenario", scenario_mm=50)
    assert r["ok"] is False and r["error"]["code"] == code, r.get("error")


def test_nodata_cell_is_not_zero():
    g = data.static_grids()
    rows, cols = np.nonzero(~np.isfinite(g["S"]) & ~np.isfinite(g["FHI"]))
    x, y = cell_center(rows[0], cols[0])
    r = point_query({"x": float(x), "y": float(y)}, rain_mode="scenario", scenario_mm=50)
    assert r["ok"] is False and r["error"]["code"] == "no_data"


@pytest.mark.parametrize("kw", [dict(rain_mode="scenario", scenario_mm=600), dict(rain_mode="scenario"),
                                dict(rain_mode="forecast", scenario_mm=50), dict(rain_mode="both")])
def test_rain_input_errors(kw):
    r = point_query({"place_id": "sch:12111217"}, **kw)
    assert r["ok"] is False and r["error"]["code"] == "invalid_input"


def test_geometry_units_and_sources():
    r = point_query({"place_id": "sch:12111217"}, rain_mode="scenario", scenario_mm=80)
    feats = r["geometry"]["features"]
    assert [f["properties"]["role"] for f in feats] == ["query_point", "cell_100m"]
    ring = np.array(feats[1]["geometry"]["coordinates"][0])
    assert ring.shape == (5, 2) and 0.0009 < np.ptp(ring[:, 0]) < 0.0012     # ~100 m in longitude
    assert r["units"]["Q_mm"] == "mm" and r["units"]["fhi"].startswith("index")
    assert {"fhi", "S", "scs_cn", "moe_schools"} <= {s["key"] for s in r["sources"]}
    assert set(r["fields"]) >= {"fhi_class", "Q_mm", "runoff_status", "Ia_mm"}
    assert r["fields"]["Ia_mm"]["name_ar"]
    json.dumps(r, ensure_ascii=False)
