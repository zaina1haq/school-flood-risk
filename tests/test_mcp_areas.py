"""Tests for MCP Part A step A3: area descriptors and `resolve_study_area`.

References: Nablus Governorate = 60,507 cells, 605.0 km² (QGIS §7); I2 windows 21 / 81 cells
around NBL-1145 (QGIS §5.1, exact-distance method).
"""
import json

import numpy as np
import pytest

from src import config
from src.schools import window_offsets
from mcp_server import areas as A
from mcp_server.tools.study_area import resolve_study_area

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]
NBL1145 = "sch:12111217"                                       # MoE schid of NBL-1145


def test_circle_mask_equals_i2_window():
    x, y = 174211.0, 180788.375                                 # centre of NBL-1145's cell (QGIS §5.1)
    for r, n in ((250, 21), (500, 81)):
        m = A.circle_mask(x, y, r)
        rows, cols = np.nonzero(m)
        dr, dc = window_offsets(r)
        assert m.sum() == n
        assert set(zip(rows - 365, cols - 356)) == set(zip(dr, dc))


def test_circle_mask_near_grid_edge_is_clipped():
    m = A.circle_mask(config.GRID_LEFT + 50, config.GRID_TOP - 50, 250)    # centre of cell (0, 0)
    assert 0 < m.sum() < 21


def test_governorate_nablus_matches_qgis():
    r = resolve_study_area({"type": "governorate", "name": "Nablus"})
    assert r["ok"], r
    t, s = r["technical"], r["simple"]
    assert t["cells"] == 60507 and t["valid_cells"] == 60507
    assert round(t["area_geometry_km2"], 1) == 605.0 and s["area_km2"] == 605.07
    assert s["governorates"] == [{"name_en": "Nablus", "name_ar": "نابلس", "share_pct": 100.0}]
    assert r["query"]["area_normalized"] == {"type": "governorate", "pcode": "PSE.001.004"}
    assert r["geometry"]["type"] == "Feature" and r["geometry"]["geometry"]["type"] in ("Polygon", "MultiPolygon")
    assert r["warnings"] == []


def test_governorate_by_arabic_name_and_pcode_agree():
    a = resolve_study_area({"type": "governorate", "name": "الخليل"})
    b = resolve_study_area({"type": "governorate", "pcode": "PSE.001.011"})
    assert a["technical"]["cells"] == b["technical"]["cells"] > 0


def test_school_with_radius_equals_i2():
    for r, n in ((250, 21), (500, 81)):
        res = resolve_study_area({"type": "place", "place_id": NBL1145, "radius_m": r})
        assert res["ok"] and res["technical"]["cells"] == n
        assert (res["technical"]["centre_x"], res["technical"]["centre_y"]) == (174211.0, 180788.375)
        assert "school_point" in [l["key"] for l in res["limitations"]]


def test_school_by_id_name():
    res = resolve_study_area({"type": "name", "name": "NBL-1145", "radius_m": 500})
    assert res["ok"] and res["technical"]["cells"] == 81


def test_named_point_without_radius_needs_radius():
    for d in ({"type": "name", "name": "Beit Furik"}, {"type": "place", "place_id": "gn:284339"},
              {"type": "point", "lat": 32.2, "lon": 35.3}):
        r = resolve_study_area(d)
        assert r["ok"] is False and r["error"]["code"] == "needs_radius", d
        assert r["error"]["message_ar"]


def test_ambiguous_name_returns_candidates():
    r = resolve_study_area({"type": "name", "name": "Nablus", "radius_m": 1000})
    assert r["ok"] is False and r["error"]["code"] == "ambiguous_place"
    assert [c["place_id"] for c in r["error"]["candidates"]] == ["gov:PSE.001.004", "gn:282615"]


def test_uncertain_spelling_is_not_accepted():
    r = resolve_study_area({"type": "name", "name": "Naplus", "radius_m": 1000})
    assert r["ok"] is False and r["error"]["code"] == "ambiguous_place"
    assert r["error"]["details"]["resolution"] == "needs_confirmation"


def test_unknown_and_unlocated_places():
    r = resolve_study_area({"type": "name", "name": "Xqzzyville", "radius_m": 500})
    assert r["error"]["code"] == "unknown_place"
    r = resolve_study_area({"type": "place", "place_id": "gn:0", "radius_m": 500})
    assert r["error"]["code"] == "unknown_place"
    # F08 (16 Dec): بيتا (loc:151215) now has a PCBS polygon point; بيت عنون (loc:502680) stays unlocated
    r = resolve_study_area({"type": "place", "place_id": "loc:502680", "radius_m": 500})
    assert r["error"]["code"] == "data_unavailable" and "502680" in r["error"]["message_en"]


def test_point_with_radius_wgs84_and_palestine_grid_agree():
    # off-centre point: no cell centre lies within 1 cm of the circle, so the ~1 cm WGS84 round
    # trip cannot change the count (a point exactly on a cell centre has 12 cells ON the circle)
    x, y = 174211.0 + 13.7, 180788.375 + 21.3
    lon, lat = A.to_wgs84(x, y)
    a = resolve_study_area({"type": "point", "lat": lat, "lon": lon, "radius_m": 500})
    b = resolve_study_area({"type": "point", "x": x, "y": y, "radius_m": 500})
    assert a["ok"] and b["ok"] and a["technical"]["cells"] == b["technical"]["cells"]
    assert 75 <= a["technical"]["cells"] <= 85
    assert a["simple"]["governorates"][0]["name_en"] == "Nablus"


@pytest.mark.parametrize("d, code", [
    ({"type": "point", "lat": 31.5, "lon": 34.45, "radius_m": 1000}, "outside_coverage"),   # Gaza
    ({"type": "point", "lat": 48.85, "lon": 2.35, "radius_m": 1000}, "outside_coverage"),   # Paris
    ({"type": "governorate", "name": "Gaza"}, "outside_coverage"),
    ({"type": "governorate", "name": "Atlantis"}, "unknown_place"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": 0}, "invalid_input"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": -5}, "invalid_input"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": 20001}, "invalid_input"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": "far"}, "invalid_input"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": float("nan")}, "invalid_input"),
    ({"type": "point", "lat": 132.2, "lon": 35.3, "radius_m": 500}, "invalid_input"),
    ({"type": "point", "lat": True, "lon": 35.3, "radius_m": 500}, "invalid_input"),
    ({"type": "point", "radius_m": 500}, "invalid_input"),
    ({"type": "point", "lat": 32.2, "lon": 35.3, "radius_m": 30}, "invalid_input"),           # no cell centre
    ({"type": "circle"}, "invalid_input"),
    ("Nablus", "invalid_input"),
    ({"type": "governorate", "name": "Nablus", "radius_m": 500}, "invalid_input"),
])
def test_invalid_and_outside_areas(d, code):
    r = resolve_study_area(d)
    assert r["ok"] is False and r["error"]["code"] == code, (d, r.get("error"))


def _square(lon, lat, h=0.01):
    return {"type": "Polygon", "coordinates": [[[lon - h, lat - h], [lon + h, lat - h], [lon + h, lat + h],
                                                 [lon - h, lat + h], [lon - h, lat - h]]]}


def test_polygon_inside_nablus():
    r = resolve_study_area({"type": "polygon", "geojson": _square(35.26, 32.22)})
    assert r["ok"] and r["technical"]["cells"] > 300
    t = r["technical"]
    assert abs(t["cells"] * 1e4 / 1e6 - t["area_geometry_km2"]) < 0.05      # cell rule ≈ geometric area


def test_polygon_across_governorates_lists_both():
    # a box spanning the Nablus / Salfit boundary south-west of Nablus city
    r = resolve_study_area({"type": "polygon", "geojson": _square(35.17, 32.13, 0.05)})
    assert r["ok"]
    names = [g["name_en"] for g in r["simple"]["governorates"]]
    assert {"Nablus", "Salfit"} <= set(names)
    assert abs(sum(g["share_pct"] for g in r["technical"]["governorates"])
               + 100 * r["technical"]["cells_outside_governorates"] / r["technical"]["cells"] - 100) < 0.1


def test_polygon_feature_and_palestine_grid_crs():
    f = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [[
        [173000, 180000], [175000, 180000], [175000, 182000], [173000, 182000], [173000, 180000]]]}}
    r = resolve_study_area({"type": "polygon", "geojson": f, "crs": "EPSG:28191"})
    assert r["ok"] and r["technical"]["cells"] == 400                        # 2 km x 2 km = 400 cells


@pytest.mark.parametrize("gj, code", [
    ({"type": "Polygon", "coordinates": [[[35.2, 32.2], [35.3, 32.3], [35.3, 32.2], [35.2, 32.3], [35.2, 32.2]]]},
     "invalid_input"),                                                       # bow-tie (self-crossing)
    ({"type": "Point", "coordinates": [35.2, 32.2]}, "invalid_input"),
    ({"type": "Polygon", "coordinates": "nonsense"}, "invalid_input"),
    ({"type": "FeatureCollection", "features": []}, "invalid_input"),
    ({"type": "Polygon", "coordinates": [[[173000, 180000], [175000, 180000], [175000, 182000], [173000, 180000]]]},
     "invalid_input"),                                                       # metres given as lon/lat
    (_square(34.45, 31.5), "outside_coverage"),                              # Gaza
])
def test_invalid_polygons(gj, code):
    r = resolve_study_area({"type": "polygon", "geojson": gj})
    assert r["ok"] is False and r["error"]["code"] == code, r.get("error")


def test_too_many_vertices():
    n = A.POLYGON_MAX_VERTICES + 10
    ang = np.linspace(0, 2 * np.pi, n)
    ring = [[35.25 + 0.01 * np.cos(t), 32.22 + 0.01 * np.sin(t)] for t in ang[:-1]]
    ring.append(ring[0])
    r = resolve_study_area({"type": "polygon", "geojson": {"type": "Polygon", "coordinates": [ring]}})
    assert r["error"]["code"] == "too_large"


def test_partial_coverage_is_warned():
    # circle centred at the western edge of the data (part of it has no data)
    g = A.valid_mask()
    rows, cols = np.nonzero(g)
    i = np.argmin(cols)
    from src.grid import cell_center
    x, y = cell_center(rows[i], cols[i])
    r = resolve_study_area({"type": "point", "x": float(x), "y": float(y), "radius_m": 1000})
    assert r["ok"] and "partial_coverage" in r["warnings"]
    assert 0 < r["simple"]["data_coverage_pct"] < 100


def test_study_area_and_result_structure():
    r = resolve_study_area({"type": "study_area"})
    # union of cells with S or FHI data = 563,636; both valid = 561,860 (S 563,470, FHI 562,026)
    # F04 (15 Dec): coverage is per layer; the study area itself is fully covered by S or FHI
    t = r["technical"]
    assert r["ok"] and t["cells"] == 563636 and t["valid_cells"] == 563636 and t["coverage_layer"] == "any"
    assert t["coverage_by_layer"]["FHI"]["valid_cells"] == 562026
    assert t["coverage_by_layer"]["S"]["valid_cells"] == 563470
    assert t["coverage_by_layer"]["FHI"]["nodata_cells_in_study_area"] == 1610
    assert t["coverage_by_layer"]["S"]["nodata_cells_in_study_area"] == 166
    assert {"fhi_nodata_cells_in_area", "soil_nodata_cells_in_area"} <= set(r["warnings"])
    assert "partial_coverage" not in r["warnings"] and r["simple"]["coverage_status"] == "ok"
    assert {s["key"] for s in r["sources"]} >= {"codab", "S", "fhi"}
    assert r["units"]["area_dunum"].startswith("dunum")
    assert "cell_100m" in [l["key"] for l in r["limitations"]]
    json.dumps(r, ensure_ascii=False)
