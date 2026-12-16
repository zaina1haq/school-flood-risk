"""Step 10.1: the Arabic acceptance set is complete, and the MCP tools reach its reference answers.

The references come from the raw files (scripts/acceptance_references.py), not from the tools, so the second part
is an early, tool-level check of 10.2. It does not test the agent (9.1): that is run_acceptance.py in 10.2.
"""
import csv
import json
from pathlib import Path

import pytest

from src import config

ACC = Path(__file__).resolve().parents[1] / "tests" / "acceptance"
ROWS = list(csv.DictReader(open(ACC / "queries_ar.csv", encoding="utf-8-sig")))
BY_ID = {r["id"]: r for r in ROWS}
TOOLS = {"search_places", "resolve_study_area", "point_query", "runoff_scenario", "area_by_class", "schools_near",
         "school_profile", "schools_in_area", "aggregate", "list_layers", "describe_layer", "pcbs_indicator",
         "search_documents"}


# ------------------------------------------------------------------ the set itself (no data needed)

def test_set_size_and_ids():
    assert 25 <= len(ROWS) <= 30 and len(BY_ID) == len(ROWS)
    assert all(r["query_ar"].strip() and r["expected_answer"].strip() and r["reference"].strip() for r in ROWS)


def test_categories_cover_the_plan():
    cats = " ".join(r["category"] for r in ROWS)
    for edge in ("outside_coverage", "no_results", "service_unavailable", "no_passage"):      # mandatory (M7e)
        assert f"{edge} (mandatory edge case)" in cats
    counts = {k: sum(k in r["category"] for r in ROWS) for k in ("follow_up", "pcbs", "rag", "integrated", "ambiguous")}
    assert counts["follow_up"] >= 5 and counts["pcbs"] >= 4 and counts["rag"] >= 3 and counts["integrated"] >= 2
    assert counts["ambiguous"] >= 2


def test_expected_tools_exist_and_follow_ups_chain():
    for r in ROWS:
        names = {t.strip().split(" ")[0] for t in r["expected_tools"].replace("(", " ").split(";")}
        assert names <= TOOLS, (r["id"], names - TOOLS)
        if r["depends_on"]:
            prev = BY_ID[r["depends_on"]]
            assert prev["conversation"] == r["conversation"] and int(prev["turn"]) == int(r["turn"]) - 1


def test_map_inputs_exist():
    for r in ROWS:
        if r["selection"]:
            sel = json.loads(r["selection"])
            if "file" in sel:
                assert (ACC / sel["file"]).exists()
            else:
                assert -90 <= sel["lat"] <= 90 and -180 <= sel["lon"] <= 180


# ------------------------------------------------------------------ the tools reach the references

needs_data = pytest.mark.skipif(not config.GAZETTEER_PATH.exists() or not config.PCBS_INDICATORS_PATH.exists(),
                                reason="gazetteer or PCBS files not on this machine")


def _tools():
    from mcp_server import server
    return server


def _poly(name):
    return {"type": "polygon", "geojson": json.loads((ACC / "inputs" / name).read_text())["features"][0]["geometry"],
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
    s = S.area_by_class(_poly("Q07_polygon.geojson"))["simple"]
    assert {c["fhi_class"]: c["area_km2"] for c in s["classes"] if c["area_km2"]} == {3: 0.22, 4: 1.70, 5: 4.46}
    assert {c["fhi_class"]: c["area_dunum"] for c in s["classes"] if c["area_dunum"]} == {3: 220, 4: 1700, 5: 4460}
    beyond = S.area_by_class(_poly("Q07_polygon.geojson"), school_distance_m=500)["simple"]["schools"]["beyond"]
    assert {c["fhi_class"]: c["area_km2"] for c in beyond if c["area_km2"]} == {4: 0.10, 5: 0.07}
    r = S.area_by_class(_poly("Q16_polygon.geojson"))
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
