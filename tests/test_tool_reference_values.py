"""Reference values of the MCP tools, computed independently from the raw files and checked in QGIS
(docs/QGIS_VALIDATION.md): point and school values, schools near named places, areas by FHI class, counts and PCBS
values. The two drawn areas are in tests/fixtures/ (area_a: within and beyond 500 m of schools; area_b: partly
without FHI).
"""
import json
from pathlib import Path

import pytest

from src import config

FIXTURES = Path(__file__).resolve().parent / "fixtures"


# ------------------------------------------------------------------ the tools reach the reference values

needs_data = pytest.mark.skipif(not config.GAZETTEER_PATH.exists() or not config.PCBS_INDICATORS_PATH.exists(),
                                reason="gazetteer or PCBS files not on this machine")


def _tools():
    from mcp_server import server
    return server


def _poly(name):
    return {"type": "polygon", "geojson": json.loads((FIXTURES / name).read_text())["features"][0]["geometry"],
            "crs": "EPSG:4326"}


@needs_data
def test_point_and_school_values():
    S = _tools()
    r = S.point_query({"lat": 32.221106, "lon": 35.254613}, rain_mode="scenario", scenario_mm=80)["technical"]
    assert (r["row"], r["col"], r["fhi_class"], r["S_mm"]) == (365, 356, 5, 90) and round(r["Q_mm"], 3) == 25.289
    r = S.point_query({"lat": 32.221106, "lon": 35.254613}, rain_mode="scenario", scenario_mm=100)["technical"]
    assert round(r["Q_mm"], 3) == 39.093
    r = S.point_query({"lat": 31.764789, "lon": 35.555479}, rain_mode="scenario", scenario_mm=50)
    assert r["technical"]["fhi_class"] == 0 and r["technical"]["fhi"] is None and round(r["technical"]["Q_mm"], 3) == 0.263
    assert S.point_query({"lat": 31.5, "lon": 34.45}, rain_mode="scenario", scenario_mm=50)["error"]["code"] == "outside_coverage"
    p = S.school_profile("NBL-1047", rain_mode="none")["simple"]["part1_static_susceptibility"]
    assert (p["fhi"], p["fhi_class"]) == (4.79, 3)
    q = [S.school_profile(s, rain_mode="scenario", scenario_mm=80)["simple"]["part2_modelled_runoff"]["runoff_mm"]
         for s in ("NBL-1145", "NBL-1257")]
    assert [round(x, 3) for x in q] == [25.289, 9.675]


@needs_data
def test_schools_near_named_places():
    S = _tools()
    ids = lambda r: [s["school_id"] for s in r["simple"]["schools"]]           # noqa: E731
    assert ids(S.schools_near({"name": "قبلان"}, radius_m=500, rain_mode="none")) == ["NBL-1044", "NBL-1047", "NBL-1088"]
    r = S.schools_near({"name": "قبلان"}, radius_m=800, rain_mode="none")
    assert ids(r) == ["NBL-1044", "NBL-1047", "NBL-1088", "NBL-1048", "NBL-1046", "NBL-1072"]
    assert [round(s["distance_m"], 1) for s in r["simple"]["schools"]][:3] == [399.9, 441.1, 485.2]
    assert S.schools_near({"name": "سالم"}, radius_m=250, rain_mode="none")["error"]["code"] == "no_results"
    assert S.search_places("حوارة")["simple"]["resolution"] == "ambiguous"
    assert S.schools_in_area({"type": "name", "name": "بيتا"}, rain_mode="none")["error"]["code"] == "needs_radius"


@needs_data
def test_area_values():
    S = _tools()
    s = S.area_by_class(_poly("area_a.geojson"))["simple"]
    assert {c["fhi_class"]: c["area_km2"] for c in s["classes"] if c["area_km2"]} == {3: 0.22, 4: 1.70, 5: 4.46}
    assert {c["fhi_class"]: c["area_dunum"] for c in s["classes"] if c["area_dunum"]} == {3: 220, 4: 1700, 5: 4460}
    beyond = S.area_by_class(_poly("area_a.geojson"), school_distance_m=500)["simple"]["schools"]["beyond"]
    assert {c["fhi_class"]: c["area_km2"] for c in beyond if c["area_km2"]} == {4: 0.10, 5: 0.07}
    r = S.area_by_class(_poly("area_b.geojson"))
    assert r["simple"]["fhi_coverage_pct"] == pytest.approx(68.17, abs=0.01) and "partial_coverage" in r["warnings"]
    r = S.runoff_scenario({"type": "governorate", "name": "نابلس"}, rain_mode="scenario", scenario_mm=50)["simple"]
    assert r["pct_of_valid_area_with_runoff"] == pytest.approx(83.83, abs=0.05)


@needs_data
def test_counts_and_pcbs():
    S = _tools()
    g = {x["group"]: x["n_schools"] for x in S.aggregate("fhi_class", rain_mode="none")["simple"]["groups"]}
    assert g == {5: 189, 4: 100, 3: 33, 2: 1}
    loc = {x["label_ar"]: x["n_schools"] for x in S.aggregate("locality", rain_mode="none")["simple"]["groups"]}
    assert len(loc) == 60 and (loc["نابلس"], loc["بيتا"], loc["عقربا"], loc["الطويل وتل الخشبة"]) == (135, 11, 7, 1)
    vh = [x for x in S.aggregate("fhi_class", rain_mode="scenario", scenario_mm=30)["simple"]["groups"] if x["group"] == 5][0]
    assert vh["n_schools"] == 189 and vh["by_runoff_status"]["runoff_at_school"] == 157
    assert S.pcbs_indicator("population_census", "بيتا")["simple"]["value"] == 11682
    assert S.pcbs_indicator("schools_all_authorities", "نابلس", "2024/2025")["simple"]["value"] == 347
    r = S.pcbs_indicator("schools_government", "بيتا")
    assert r["error"]["code"] == "incompatible_geography" and "governorate" in r["error"]["details"]["published_levels"]
    assert S.pcbs_indicator("schools_government", "نابلس", "2024/2025")["simple"]["value"] == 282
    assert S.list_layers()["simple"]["n_layers"] == 15
