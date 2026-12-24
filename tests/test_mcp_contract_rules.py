"""Regression tests for the MCP tool contract rules: layer-specific coverage, denominators, school
summaries, small runoff values, search counts, distance basis, internal errors, location forms, CRS names
and descriptions. The forecast-bundle and CRS corrections have their own tests in test_forecast_bundle.py,
test_mcp_data.py, test_rain.py and test_grid.py. Every test here reproduces a reported case
and checks the corrected behaviour (contracts in docs/MCP_TOOLS.md).

Reference values: Nablus Governorate 60,507 cells; FHI classes [0, 1505, 14380, 34777, 9845];
NBL-1145: S 90 mm, Ia 18 mm, FHI 6.99 class 5, Q(80 mm) = 25.289474 mm; Q(18.1 mm) ~ 0.000111 mm.
Layer-only cells (EPSG:28191): x=171511 y=217188.375 has S=212 and no FHI; x=167211 y=214188.375
has FHI 5.57 and no S. Study area: S|FHI 563,636 cells, FHI 562,026, S 563,470.
"""
import asyncio
import json

import numpy as np
import pytest

from src import config
from mcp_server import areas as A
from mcp_server import data
from mcp_server.responses import ERROR_CODES, mm_display, mm_value
from mcp_server.tools.area_tools import area_by_class, runoff_scenario
from mcp_server.tools.point_query import point_query
from mcp_server.tools.schools_near import schools_near
from mcp_server.tools.search_places import search_places
from mcp_server.tools.study_area import resolve_study_area

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]

NABLUS = {"type": "governorate", "pcode": "PSE.001.004"}
NBL1145 = {"place_id": "sch:12111217"}
S_ONLY = {"type": "point", "x": 171511, "y": 217188.375}
FHI_ONLY = {"type": "point", "x": 167211, "y": 214188.375}
# 3 km x 3 km square across the top edge of the data grid (top = 217338.375): 9 km² of which
# 4.984875 km² lie north of the grid
EDGE_SQUARE = {"type": "polygon", "crs": "EPSG:28191", "geojson": {"type": "Polygon", "coordinates": [
    [[170000, 216000], [173000, 216000], [173000, 219000], [170000, 219000], [170000, 216000]]]}}


@pytest.fixture(autouse=True)
def _fresh():
    data.clear_caches()


# ============================================================ layer-specific coverage
def test_f04_s_only_cell_runoff_works_and_fhi_is_no_data_not_outside():
    one = {**S_ONLY, "radius_m": 50}                      # only the centre cell
    r = runoff_scenario(one, rain_mode="scenario", scenario_mm=80)
    assert r["ok"], r
    assert r["simple"]["coverage_layer"] == "runoff" and r["simple"]["data_coverage_pct"] == 100.0
    r = area_by_class(one)
    assert r["ok"] is False and r["error"]["code"] == "no_data"           # before 15 Dec: outside_coverage
    assert r["error"]["details"]["layer"] == "fhi" and r["error"]["details"]["study_area_cells"] == 1
    r = resolve_study_area(one)
    assert r["ok"] and r["simple"]["fhi_coverage_pct"] == 0.0 and r["simple"]["soil_coverage_pct"] == 100.0
    assert "fhi_nodata_cells_in_area" in r["warnings"]


def test_f04_fhi_only_cell_class_works_and_runoff_is_no_data():
    one = {**FHI_ONLY, "radius_m": 50}
    r = area_by_class(one)
    assert r["ok"], r
    assert [c["cells"] for c in r["technical"]["fhi_classes"]["classes"]] == [0, 0, 0, 1, 0]   # FHI 5.57 -> class 4
    r = runoff_scenario(one, rain_mode="scenario", scenario_mm=80)
    assert r["ok"] is False and r["error"]["code"] == "no_data"
    assert "soil storage S" in r["error"]["message_en"] and r["error"]["details"]["layer"] == "runoff"
    r = resolve_study_area(one)
    assert r["ok"] and r["simple"]["fhi_coverage_pct"] == 100.0 and r["simple"]["soil_coverage_pct"] == 0.0


def test_f04_mixed_area_reports_each_layer_separately():
    area = {**S_ONLY, "radius_m": 400}
    fhi, run = area_by_class(area), runoff_scenario(area, rain_mode="scenario", scenario_mm=80)
    assert fhi["ok"] and run["ok"]
    assert fhi["simple"]["coverage_layer"] == "fhi" and run["simple"]["coverage_layer"] == "runoff"
    # the headline coverage of each tool is its own layer, and both tools report both layers
    assert fhi["simple"]["data_coverage_pct"] == fhi["simple"]["fhi_coverage_pct"] == 58.33
    assert run["simple"]["data_coverage_pct"] == run["simple"]["soil_coverage_pct"] == 61.11
    assert fhi["simple"]["soil_coverage_pct"] == run["simple"]["soil_coverage_pct"]
    assert "partial_coverage" in fhi["warnings"] and "partial_coverage" in run["warnings"]


def test_f04_outside_the_data_is_still_outside_coverage():
    for area in ({"type": "point", "lat": 31.5, "lon": 34.45, "radius_m": 1000},          # Gaza
                 {"type": "governorate", "name": "Gaza"}):
        for r in (area_by_class(area), runoff_scenario(area, rain_mode="scenario", scenario_mm=80),
                  resolve_study_area(area)):
            assert r["ok"] is False and r["error"]["code"] == "outside_coverage", r


def test_f04_whole_study_area_layers():
    t = resolve_study_area({"type": "study_area"})["technical"]
    assert t["study_area_cells"] == t["cells"] == 563636 and t["cells_outside_study_area"] == 0
    assert t["coverage_by_layer"]["FHI"]["valid_cells"] == 562026
    assert t["coverage_by_layer"]["S"]["valid_cells"] == 563470


def test_f04_layer_masks_are_not_coupled():
    g = data.static_grids()
    assert int((A.layer_mask("runoff") & ~A.layer_mask("fhi")).sum()) == 1610
    assert int((A.layer_mask("fhi") & ~A.layer_mask("runoff")).sum()) == 166
    assert (A.layer_mask("fhi") == (g["FHI_class"] > 0)).all()             # class mask = FHI mask


# ============================================================ denominators and areas
def test_f05_full_coverage_nablus_denominators_agree():
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=80)
    s = r["simple"]
    assert s["pct_of_area_with_data"] == 100.0 and s["nodata_area_km2"] == 0.0
    assert s["pct_of_valid_area_with_runoff"] == pytest.approx(s["pct_of_whole_area_with_runoff"], abs=0.05)
    assert "pct_of_area_with_runoff" not in s                              # ambiguous name removed
    assert round(r["technical"]["summary"]["mean_Q_mm_exact"], 6) == 6.566419
    assert "no data" not in s["message_en"]


@pytest.mark.parametrize("mm, mean_q", [(50, 0.849979), (80, 6.566419), (100, 13.102488)])
def test_f05_nablus_scenario_references_unchanged(mm, mean_q):
    s = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=mm)["technical"]["summary"]
    assert s["valid_cells"] == 60507 and round(s["mean_Q_mm_exact"], 6) == mean_q


def test_f05_polygon_reaching_outside_the_grid():
    r = runoff_scenario(EDGE_SQUARE, rain_mode="scenario", scenario_mm=80)
    assert r["ok"], r
    s, t = r["simple"], r["technical"]
    assert s["area_geometry_km2"] == 9.0 and t["area_geometry_outside_grid_km2"] == pytest.approx(4.984875)
    assert t["cells"] == 390 and s["area_km2"] == 3.9                        # cells inside the grid only
    w = t["summary"]
    assert w["area_cells"] == 390 and w["valid_cells"] == 184 and w["nodata_cells"] == 206
    assert w["nodata_cells_outside_study_area"] + w["nodata_cells_in_study_area"] == 206
    assert s["pct_of_area_with_data"] == round(100 * 184 / 390, 2)
    assert s["pct_of_valid_area_with_runoff"] == round(100 * w["cells_with_runoff"] / 184, 1)
    assert s["pct_of_whole_area_with_runoff"] == round(100 * w["cells_with_runoff"] / 390, 2)
    assert s["pct_of_whole_area_with_runoff"] < s["pct_of_valid_area_with_runoff"]
    assert "unknown (not zero)" in s["message_en"] and "وليس صفرًا" in s["message_ar"]


def test_f05_partial_area_by_class_names_the_valid_area():
    r = area_by_class(EDGE_SQUARE)
    s = r["simple"]
    assert r["ok"] and 0 < s["pct_of_area_with_data"] < 100
    assert sum(c["area_km2"] for c in s["classes"]) == pytest.approx(s["valid_area_km2"], abs=0.02)
    assert "area with FHI data" in s["message_en"] and "have no data" in s["message_en"]
    assert r["units"]["pct_of_valid_area"].startswith("% of the cells with FHI data")


def test_f05_geometric_area_and_cell_area_are_different_numbers():
    r = resolve_study_area({"type": "place", "place_id": "sch:12111217", "radius_m": 250})
    s = r["simple"]
    assert r["technical"]["cells"] == 21 and s["area_km2"] == 0.21           # 21 whole cells
    assert r["technical"]["area_geometry_km2"] == pytest.approx(np.pi * 0.25 ** 2, rel=1e-3)   # the circle itself
    assert s["area_geometry_km2"] == 0.2 and s["area_geometry_km2"] != s["area_km2"]
    assert "cell-centre rule" in r["technical"]["area_rule"]


def test_f05_school_split_has_its_own_denominators():
    r = runoff_scenario(NABLUS, rain_mode="scenario", scenario_mm=80, school_distance_m=250)
    within = r["simple"]["schools"]["within"]
    assert set(within) >= {"valid_area_km2", "pct_of_area_with_data", "pct_of_valid_area_with_runoff",
                           "mean_runoff_mm", "mean_runoff_display"}


# ============================================================ school summaries and scope
def test_f06_all_and_displayed_summaries_are_separate():
    r = schools_near(NBL1145, radius_m=5000, rain_mode="scenario", scenario_mm=80, limit=5)
    g = r["simple"]["group"]
    assert g["schools_found"] == 172 and g["schools_shown"] == 5 and g["truncated"] is True
    every, shown = g["all_results_summary"], g["displayed_results_summary"]
    assert every["n_schools"] == 172 and shown["n_schools"] == 5
    assert sum(every["by_fhi_class"].values()) + every.get("fhi_no_data", 0) == 172
    assert sum(every["by_runoff_status"].values()) == 172
    assert sum(shown["by_fhi_class"].values()) == 5 and sum(shown["by_runoff_status"].values()) == 5
    assert "172" in every["scope"] and "listed" in shown["scope"]
    assert "by_fhi_class" not in g and "by_runoff_status" not in g        # no unscoped counts left
    assert "more_results_not_shown" in r["warnings"]


def test_f06_all_results_summary_matches_a_full_listing():
    small = schools_near(NBL1145, radius_m=5000, rain_mode="scenario", scenario_mm=80, limit=5)["simple"]["group"]
    full = schools_near(NBL1145, radius_m=5000, rain_mode="scenario", scenario_mm=80, limit=100)
    assert full["simple"]["group"]["schools_shown"] == 100
    big = schools_near(NBL1145, radius_m=5000, rain_mode="none", limit=100)["simple"]["group"]
    assert small["all_results_summary"]["by_fhi_class"] == big["all_results_summary"]["by_fhi_class"]
    assert "by_runoff_status" not in big["all_results_summary"]           # rain_mode none: no status


# ============================================================ small positive runoff
def test_f07_display_helper():
    assert mm_display(0.0) == "0 mm" and mm_value(0.0) == 0.0
    assert mm_display(0.000111) == "< 0.001 mm" and mm_display(0.000111, "ar") == "< 0.001 مم"
    assert mm_value(0.000111) == 0.000111                       # positive value never rounded to 0
    assert mm_display(0.001) == "0.001 mm" and mm_display(25.289473684) == "25.289 mm"
    assert mm_display(float("nan")) is None and mm_value(None) is None


def test_f07_nbl1145_at_18_1_mm_is_not_shown_as_zero():
    r = point_query(NBL1145, rain_mode="scenario", scenario_mm=18.1)
    t, m = r["technical"], r["simple"]["modelled_runoff"]
    assert (t["S_mm"], t["Ia_mm"]) == pytest.approx((90.0, 18.0))
    assert t["Q_mm"] == pytest.approx(0.000111, rel=0.01) and t["Q_mm"] > 0      # full precision
    assert t["runoff_status"] == "runoff_at_school"                              # status logic unchanged
    assert m["runoff_mm"] > 0 and m["runoff_display"] == "< 0.001 mm"
    assert "< 0.001 mm" in m["explanation_en"] and "0 mm of" not in m["explanation_en"]


def test_f07_nbl1145_80mm_reference_kept():
    r = point_query(NBL1145, rain_mode="scenario", scenario_mm=80)
    t = r["technical"]
    assert (t["fhi"], t["fhi_class"]) == (6.99, 5) and t["Q_mm"] == pytest.approx(25.289474, abs=1e-6)
    assert r["simple"]["modelled_runoff"]["runoff_display"] == "25.289 mm"


def test_f07_schools_and_areas_use_the_display():
    r = schools_near(NBL1145, radius_m=250, rain_mode="scenario", scenario_mm=18.1)
    first = r["simple"]["schools"][0]
    assert first["school_id"] == "NBL-1145" and first["runoff_display"] == "< 0.001 mm" and first["runoff_mm"] > 0
    a = runoff_scenario({"type": "place", "place_id": "sch:12111217", "radius_m": 50},
                        rain_mode="scenario", scenario_mm=18.1)
    assert a["simple"]["max_runoff_display"] == "< 0.001 mm" and a["simple"]["max_runoff_mm"] > 0
    assert a["technical"]["summary"]["max_Q_mm"] == 0.0                  # validated summary unchanged (2 dp)
    assert a["technical"]["summary"]["max_Q_mm_exact"] > 0


# ============================================================ search counts
@pytest.mark.parametrize("query, resolution, n_exact, n_candidates, n_displayed", [
    ("نابلس", "ambiguous", 2, 2, 2),
    ("بيتا", "resolved", 1, 6, 1),
    ("حوارة", "ambiguous", 3, 6, 3),
    ("Beita", "ambiguous", 2, 15, 2),        # PCBS-located بيتا "Beita" + GeoNames "Baytā at Taḩtā", not merged
])
def test_f09_counts_separate_exact_from_approximate(query, resolution, n_exact, n_candidates, n_displayed):
    r = search_places(query)
    s = r["simple"]
    assert s["resolution"] == resolution
    assert (s["n_exact"], s["n_candidates"], s["n_displayed"]) == (n_exact, n_candidates, n_displayed)
    assert s["n_exact"] + s["n_variant"] + s["n_approximate"] == s["n_candidates"]
    assert s["n_not_displayed_lower_quality"] == n_candidates - n_displayed
    assert s["truncated"] is False and "more_results_not_shown" not in r["warnings"]
    assert all(x["match_quality"] == "exact" for x in s["results"])
    assert "n_found" not in s                                              # ambiguous name removed


def test_f09_truncation_of_the_displayed_kind_is_warned():
    r = search_places("نابلس", limit=1)
    s = r["simple"]
    assert s["n_displayed"] == 1 and s["truncated"] is True and "more_results_not_shown" in r["warnings"]


def test_f09_approximate_results_are_labelled():
    r = search_places("Beitaa")                                   # no exact match: candidates only
    s = r["simple"]
    assert s["resolution"] == "needs_confirmation" and s["n_exact"] == 0
    assert all(x["match_quality"] in ("variant", "approximate") and x["certain"] is False for x in s["results"])


# ============================================================ distance basis
def test_f10_11_distance_basis_is_explicit():
    r = schools_near(NBL1145, radius_m=500, rain_mode="none")
    assert r["technical"]["distance_basis"] == "query_point_to_school_point"
    assert "100 m cell that contains" in r["technical"]["distance_basis_text"]
    assert all(s["distance_basis"] == "query_point_to_school_point" for s in r["simple"]["schools"])


# ============================================================ internal_error
def test_f10_12_internal_error_code_exists():
    assert "internal_error" in ERROR_CODES and "data_unavailable" in ERROR_CODES


def _call(tool, args):
    from mcp import Client
    from mcp_server.server import server

    async def go():
        async with Client(server) as c:
            return await c.call_tool(tool, args)
    return asyncio.run(go()).structured_content


def test_f10_12_unexpected_exception_becomes_a_structured_error(monkeypatch):
    import mcp_server.server as srv

    def boom(*a, **k):
        raise RuntimeError(r"secret detail C:\Users\someone\private\file.tif")
    monkeypatch.setattr(srv, "_point_query", boom)
    r = _call("point_query", {"location": {"name": "NBL-1145"}, "rain_mode": "scenario", "scenario_mm": 80})
    assert r["ok"] is False and r["error"]["code"] == "internal_error"
    text = json.dumps(r, ensure_ascii=False)
    assert "secret" not in text and "Users" not in text and "RuntimeError" not in text
    assert r["disclaimer"]["en"]


def test_f10_12_missing_dataset_is_data_unavailable_without_home_path(monkeypatch, tmp_path):
    import mcp_server.server as srv

    def missing(*a, **k):
        data._require(config.ROOT / "data" / "processed" / "does_not_exist.tif")
    monkeypatch.setattr(srv, "_area_by_class", missing)
    r = _call("area_by_class", {"area": NABLUS})
    assert r["ok"] is False and r["error"]["code"] == "data_unavailable"
    assert "data/processed/does_not_exist.tif" in r["error"]["message_en"]
    assert str(config.ROOT) not in r["error"]["message_en"]


def test_f10_12_gazetteer_message_has_no_home_path(tmp_path):
    from mcp_server import gazetteer as gz
    r = search_places("نابلس", gazetteer_path=config.ROOT / "data" / "missing_gazetteer.parquet")
    assert r["error"]["code"] == "data_unavailable" and str(config.ROOT) not in r["error"]["message_en"]
    with pytest.raises(gz.GazetteerMissing):
        gz.load_index(tmp_path / "x.parquet")


# ============================================================ contradictory locations
@pytest.mark.parametrize("loc", [
    {"name": "NBL-1145", "lat": 32.2, "lon": 35.2},
    {"place_id": "sch:12111217", "x": 174211, "y": 180788},
    {"lat": 32.2, "lon": 35.2, "x": 174211, "y": 180788},
    {"name": "NBL-1145", "place_id": "sch:12111217"},
])
def test_f10_13_several_location_forms_are_refused(loc):
    for r in (point_query(loc, rain_mode="scenario", scenario_mm=80),
              schools_near(loc, radius_m=500, rain_mode="none")):
        assert r["ok"] is False and r["error"]["code"] == "invalid_input"
        assert "several forms" in r["error"]["message_en"]


def test_f10_13_area_point_with_two_coordinate_forms_is_refused():
    r = resolve_study_area({"type": "point", "lat": 32.2, "lon": 35.2, "x": 174211, "y": 180788, "radius_m": 500})
    assert r["ok"] is False and r["error"]["code"] == "invalid_input"


# ============================================================ CRS names
SQUARE_LL = [[35.25, 32.21], [35.27, 32.21], [35.27, 32.23], [35.25, 32.23], [35.25, 32.21]]


@pytest.mark.parametrize("crs", [None, "EPSG:4326", "epsg:4326", " EPSG:4326 ", "OGC:CRS84", "crs84",
                                 "urn:ogc:def:crs:OGC:1.3:CRS84", "urn:ogc:def:crs:EPSG::4326"])
def test_f10_14_wgs84_spellings_are_accepted(crs):
    r = resolve_study_area({"type": "polygon", "crs": crs, "geojson": {"type": "Polygon", "coordinates": [SQUARE_LL]}})
    assert r["ok"], r
    assert r["query"]["area_normalized"]["crs"] == "EPSG:4326"


def test_f10_14_palestine_grid_spelling_and_unsupported_crs():
    ok_ = resolve_study_area({**EDGE_SQUARE, "crs": "epsg:28191"})
    assert ok_["ok"] and ok_["query"]["area_normalized"]["crs"] == "EPSG:28191"
    for crs in ("EPSG:2039", "EPSG:32636", "WGS84 UTM", 4326, ""):
        r = resolve_study_area({"type": "polygon", "crs": crs, "geojson": {"type": "Polygon", "coordinates": [SQUARE_LL]}})
        assert r["ok"] is False and r["error"]["code"] == "invalid_input", crs


def test_f10_14_invalid_geometry_is_refused():
    bowtie = [[35.25, 32.21], [35.27, 32.23], [35.27, 32.21], [35.25, 32.23], [35.25, 32.21]]
    r = resolve_study_area({"type": "polygon", "geojson": {"type": "Polygon", "coordinates": [bowtie]}})
    assert r["ok"] is False and r["error"]["code"] == "invalid_input"


# ============================================================ descriptions
def test_f10_8_and_15_descriptions_state_the_contracts():
    from mcp import Client
    from mcp_server.server import server

    async def go():
        async with Client(server) as c:
            return {t.name: t for t in (await c.list_tools()).tools}
    tools = asyncio.run(go())
    assert "not an area descriptor" in tools["schools_near"].description
    assert "all_results_summary" in tools["schools_near"].description
    assert "pct_of_valid_area_with_runoff" in tools["runoff_scenario"].description
    assert "match_quality" in tools["search_places"].description
    assert "same day" in json.dumps(tools["point_query"].input_schema)
    import mcp_server.tools.study_area as sa
    assert "`schools_near` does not take an area descriptor" in sa.__doc__
