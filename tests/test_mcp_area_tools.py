"""Tests for `runoff_scenario`, `area_by_class`, G1 (school distance), G2 (geometry).

References (QGIS §2, §6, §7): Nablus 60,507 cells; uniform 50 / 80 / 100 mm mean Q 0.85 / 6.566 /
13.10 mm; archived 12 Dec forecast over Nablus R max 2.7, mean 1.174 mm; FHI class cells Nablus
0 / 1,505 / 14,380 / 34,777 / 9,845; West Bank 43,425 / 84,800 / 158,312 / 205,640 / 69,849.
"""
import json
from datetime import datetime, timezone

import numpy as np
import pytest

from src import config
from src.grid import cell_center
from mcp_server import areas as A
from mcp_server import data, layers
from mcp_server.tools.area_tools import area_by_class, runoff_scenario

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]
NABLUS = {"type": "governorate", "pcode": "PSE.001.004"}
ON_14_DEC = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)
HAVE_RUN12 = (config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif").exists()


# ------------------------------------------------------------------ runoff_scenario
def test_arabic_volume_is_named_as_computed_runoff():
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=50)
    assert f"{r['technical']['summary']['runoff_volume_m3']:,} م³ من مياه الجريان السطحي المحسوب" in r["simple"]["message_ar"]


@pytest.mark.parametrize("mm, mean_q", [(50, 0.85), (80, 6.566), (100, 13.10)])
def test_nablus_scenarios_match_qgis(mm, mean_q):
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=mm)
    s = r["technical"]["summary"]
    assert r["ok"] and s["valid_cells"] == 60507
    assert round(s["mean_Q_mm_exact"], 3 if mm == 80 else 2) == mean_q
    assert s["runoff_volume_m3"] == round(float(s["mean_Q_mm_exact"]) * 60507 * 10)
    assert r["simple"]["rain_source"]["is_forecast"] is False


@pytest.mark.skipif(not HAVE_RUN12, reason="12 Dec run not on this machine")
def test_archived_forecast_over_nablus_matches_qgis():
    r = runoff_scenario(NABLUS, forecast_date="2026-12-12", now=ON_14_DEC)
    s = r["technical"]["summary"]
    assert r["ok"] and s["max_R_mm"] == 2.7 and round(s["mean_R_mm_exact"], 3) == 1.174
    assert "forecast_archived" in r["warnings"]
    assert "archived_forecast" in [l["key"] for l in r["limitations"]]


def test_tomorrow_without_forecast_is_refused():
    r = runoff_scenario(NABLUS, now=ON_14_DEC)
    assert r["ok"] is False and r["error"]["code"] == "no_forecast"


def test_zero_runoff_is_not_called_safe():
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=10)
    assert r["simple"]["pct_of_valid_area_with_runoff"] == 0.0
    assert r["simple"]["pct_of_whole_area_with_runoff"] == 0.0
    assert "does not guarantee" in r["simple"]["message_en"] and "لا يضمن" in r["simple"]["message_ar"]
    assert r["technical"]["summary"]["min_Ia_mm"] == 18.0


def test_runoff_cells_geometry():
    area = {"type": "place", "place_id": "sch:12111217", "radius_m": 1000}
    r = runoff_scenario(area, rain_mode="scenario", scenario_mm=30, include_runoff_cells=True)
    feats = [f for f in r["geometry"]["features"] if f["properties"]["role"] == "runoff_cells"]
    assert r["ok"] and feats
    assert r["geometry"]["features"][0]["properties"]["role"] == "area"
    r0 = runoff_scenario(area, rain_mode="scenario", scenario_mm=10, include_runoff_cells=True)
    assert [f for f in r0["geometry"]["features"] if f["properties"]["role"] == "runoff_cells"] == []


# ------------------------------------------------------------------ area_by_class
def test_nablus_classes_match_qgis():
    r = area_by_class(NABLUS)
    t = r["technical"]["fhi_classes"]
    assert [c["cells"] for c in t["classes"]] == [0, 1505, 14380, 34777, 9845]
    assert t["valid_cells"] == 60507 and t["nodata_cells"] == 0
    assert abs(sum(c["pct_of_valid_area"] for c in t["classes"]) - 100) < 0.05
    assert r["simple"]["classes"][3]["area_km2"] == 347.77
    assert "not a flood on a given day" in r["simple"]["message_en"]


def test_west_bank_classes_match_qgis():
    r = area_by_class({"type": "study_area"})
    assert [c["cells"] for c in r["technical"]["fhi_classes"]["classes"]] == [43425, 84800, 158312, 205640, 69849]


def test_no_runoff_in_class_tool_and_no_score():
    r = area_by_class(NABLUS)
    keys = json.dumps(r["simple"]).lower()
    assert "runoff" not in keys and "score" not in keys and "risk" not in keys


# ------------------------------------------------------------------ G1: within / beyond schools
def _union_by_circles(d):
    s = data.schools()
    m = np.zeros((config.GRID_HEIGHT, config.GRID_WIDTH), bool)
    for r, c in zip(s["row"], s["col"]):
        x, y = cell_center(r, c)
        m |= A.circle_mask(float(x), float(y), d)
    return m


@pytest.mark.parametrize("d", [250, 500])
def test_school_mask_is_union_without_double_counting(d):
    m = layers.school_distance_mask(float(d))
    assert np.array_equal(m, _union_by_circles(d))                   # independent exact-distance method
    per_school = 323 * (21 if d == 250 else 81)
    assert m.sum() < per_school                                       # overlaps counted once


def test_within_plus_beyond_equals_whole():
    r = area_by_class(NABLUS, school_distance_m=500)
    t = r["technical"]
    for k in range(5):
        assert (t["schools"]["within"]["classes"][k]["cells"] + t["schools"]["beyond"]["classes"][k]["cells"]
                == t["fhi_classes"]["classes"][k]["cells"])
    within_cells = t["schools"]["within"]["valid_cells"]
    nab = A.resolve(NABLUS).mask
    assert within_cells == int((nab & layers.school_distance_mask(500.0) & (data.static_grids()["FHI_class"] > 0)).sum())
    q = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=80, school_distance_m=500)["technical"]
    assert q["schools"]["within"]["valid_cells"] + q["schools"]["beyond"]["valid_cells"] == 60507
    assert (q["schools"]["within"]["runoff_volume_m3"] + q["schools"]["beyond"]["runoff_volume_m3"]
            - q["summary"]["runoff_volume_m3"]) in (-1, 0, 1)                           # rounding only


def test_single_school_distance_inclusion_and_exclusion():
    # NBL-1145 alone: 250 m around its cell = the 21 I2 cells; a 250 m circle around the school
    # with school_distance 250 must put exactly those cells "within" (if no other school is near)
    area = {"type": "place", "place_id": "sch:12111217", "radius_m": 250}
    r = area_by_class(area, school_distance_m=250)
    t = r["technical"]
    assert t["schools"]["within"]["valid_cells"] == 21 and t["schools"]["beyond"]["valid_cells"] == 0
    r = area_by_class({"type": "place", "place_id": "sch:12111217", "radius_m": 500}, school_distance_m=250)
    t = r["technical"]
    assert t["schools"]["within"]["valid_cells"] >= 21
    assert t["schools"]["within"]["valid_cells"] + t["schools"]["beyond"]["valid_cells"] == 81


def test_schools_outside_nablus_warning():
    r = area_by_class({"type": "governorate", "name": "Hebron"}, school_distance_m=500)
    assert r["ok"] and "schools_outside_nablus_not_in_layer" in r["warnings"]
    assert r["technical"]["schools"]["within"]["valid_cells"] == 0
    assert "schools_2015_nablus" in [l["key"] for l in r["limitations"]]


@pytest.mark.parametrize("d", [0, -100, 5001, "near", True, float("inf")])
def test_invalid_school_distance(d):
    for fn in (area_by_class, lambda a, **k: runoff_scenario(a, rain_mode="scenario", scenario_mm=80, **k)):
        r = fn(NABLUS, school_distance_m=d)
        assert r["ok"] is False and r["error"]["code"] == "invalid_input"


# ------------------------------------------------------------------ G2: class geometry
def test_class_polygons_cover_exactly_the_counted_cells():
    import shapely
    from shapely.geometry import shape
    area = {"type": "place", "place_id": "sch:12111217", "radius_m": 2000}
    r = area_by_class(area, include_geometry=True)
    feats = [f for f in r["geometry"]["features"] if f["properties"]["role"] == "fhi_class"]
    tf = A._tf(True)
    by_class = {}
    for f in feats:
        g = shapely.transform(shape(f["geometry"]), lambda c: np.column_stack(tf.transform(c[:, 0], c[:, 1])))
        by_class[f["properties"]["fhi_class"]] = by_class.get(f["properties"]["fhi_class"], 0) + g.area
    for c in r["technical"]["fhi_classes"]["classes"]:
        assert abs(by_class.get(c["fhi_class"], 0) - c["cells"] * 1e4) <= max(1.0, 1e-3 * c["cells"] * 1e4)


def test_geometry_size_limit():
    r = area_by_class({"type": "study_area"}, include_geometry=True)
    assert r["ok"] is False and r["error"]["code"] == "too_large"
    assert r["error"]["details"]["vertices"] > layers.MAX_GEOMETRY_VERTICES
    r = area_by_class(NABLUS, include_geometry=True)
    assert r["ok"] and len(r["geometry"]["features"]) > 100


@pytest.mark.parametrize("fn, kw", [(area_by_class, {"include_geometry": "yes"}),
                                    (runoff_scenario, {"include_runoff_cells": 1, "rain_mode": "scenario", "scenario_mm": 5})])
def test_flags_must_be_boolean(fn, kw):
    assert fn(NABLUS, **kw)["error"]["code"] == "invalid_input"


# ------------------------------------------------------------------ errors and structure
@pytest.mark.parametrize("area, code", [
    ({"type": "governorate", "name": "Gaza"}, "outside_coverage"),
    ({"type": "name", "name": "Nablus"}, "ambiguous_place"),
    ({"type": "point", "lat": 32.2, "lon": 35.3}, "needs_radius"),
    (None, "invalid_input"),
])
def test_area_errors(area, code):
    assert area_by_class(area)["error"]["code"] == code
    assert runoff_scenario(area, rain_mode="scenario", scenario_mm=80)["error"]["code"] == code


def test_result_structure():
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=80, school_distance_m=250)
    assert r["ok"] and r["query"]["area_normalized"] == {"type": "governorate", "pcode": "PSE.001.004"}
    assert r["units"]["runoff_volume_m3"] == "m³"
    assert {"codab", "S", "fhi", "scs_cn", "moe_schools"} <= {s["key"] for s in r["sources"]}
    assert {"no_routing", "scenario_hypothetical", "schools_2015_nablus"} <= {l["key"] for l in r["limitations"]}
    json.dumps(r, ensure_ascii=False)
