"""Tests for MCP Part A step A6: `schools_near` (I1/I2 for a group of schools)."""
import json
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from src import config
from mcp_server import data
from mcp_server.tools.schools_near import schools_near

pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")]
NBL1145 = {"place_id": "sch:12111217"}
ON_14_DEC = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)


def test_schools_within_distance_match_an_independent_buffer_selection():
    import geopandas as gpd
    s = data.schools()
    centre = s[s.school_id == "NBL-1145"].geometry.iloc[0]
    expected = set(s[s.geometry.distance(centre) <= 1000].school_id)
    r = schools_near(NBL1145, radius_m=1000, rain_mode="none", limit=100)
    got = [x["school_id"] for x in r["simple"]["schools"]]
    assert r["ok"] and set(got) == expected and len(got) == r["simple"]["group"]["schools_found"]
    d = [x["distance_m"] for x in r["simple"]["schools"]]
    assert d == sorted(d) and d[0] == 0.0 and got[0] == "NBL-1145"
    assert all(x <= 1000 for x in d)


def test_values_equal_the_step_5_1_screening_table():
    path = config.RESULTS / "school_screening_nablus_TEST_uniform80.csv"
    if not path.exists():
        pytest.skip("screening table not on this machine")
    ref = pd.read_csv(path).set_index("school_id")
    r = schools_near(NBL1145, radius_m=1500, rain_mode="scenario", scenario_mm=80, limit=100)
    assert r["ok"] and len(r["technical"]["schools"]) > 10
    for t in r["technical"]["schools"]:
        row = ref.loc[t["school_id"]]
        assert t["fhi_class"] == row.fhi_class and t["Q_mm"] == pytest.approx(row.Q_mm, abs=1e-3)
        assert t["i2_500"]["coverage_status"] == row.coverage_500


def test_group_counts_add_up_and_are_counts_only():
    r = schools_near(NBL1145, radius_m=1500, rain_mode="scenario", scenario_mm=30, limit=100)
    g = r["simple"]["group"]
    shown, every = g["displayed_results_summary"], g["all_results_summary"]          # F06 (15 Dec)
    assert sum(shown["by_fhi_class"].values()) == g["schools_shown"] == len(r["simple"]["schools"])
    assert sum(shown["by_runoff_status"].values()) == g["schools_shown"]
    assert sum(every["by_fhi_class"].values()) + every.get("fhi_no_data", 0) == g["schools_found"]
    assert sum(every["by_runoff_status"].values()) == g["schools_found"]
    for k in json.dumps(g).lower().split('"'):
        assert "score" not in k and "risk" not in k


def test_radius_is_required_and_validated():
    for rad, code in ((None, "needs_radius"), (0, "invalid_input"), (-1, "invalid_input"),
                      (20001, "invalid_input"), ("1 km", "invalid_input")):
        r = schools_near(NBL1145, radius_m=rad, rain_mode="none")
        assert r["ok"] is False and r["error"]["code"] == code, rad


def test_no_school_nearby_and_outside_layer_coverage():
    r = schools_near({"place_id": "gn:282239"}, radius_m=1000, rain_mode="none")      # Ramallah city
    assert r["ok"] is False and r["error"]["code"] == "no_results"
    assert "Nablus Governorate only" in r["error"]["message_en"]
    assert r["error"]["details"]["in_school_layer_coverage"] is False


def test_limit_and_more_results_warning():
    r = schools_near(NBL1145, radius_m=3000, rain_mode="none", limit=5)
    assert r["ok"] and len(r["simple"]["schools"]) == 5
    assert r["simple"]["group"]["schools_found"] > 5 and "more_results_not_shown" in r["warnings"]
    for lim in (0, 101, "5", True):
        assert schools_near(NBL1145, radius_m=500, rain_mode="none", limit=lim)["error"]["code"] == "invalid_input"


def test_forecast_rules_apply():
    r = schools_near(NBL1145, radius_m=500, now=ON_14_DEC)
    assert r["ok"] is False and r["error"]["code"] == "no_forecast"
    r = schools_near(NBL1145, radius_m=500, rain_mode="none", scenario_mm=50)
    assert r["error"]["code"] == "invalid_input"
    r = schools_near(NBL1145, radius_m=500, rain_mode="nowcast")
    assert r["error"]["code"] == "invalid_input"


def test_static_only_mode_has_no_runoff():
    r = schools_near(NBL1145, radius_m=500, rain_mode="none")
    assert r["ok"] and r["simple"]["rain_source"] is None
    assert all("runoff_status" not in x for x in r["simple"]["schools"])
    assert "no_routing" not in [l["key"] for l in r["limitations"]]


def test_names_never_show_latin_text_as_arabic():
    r = schools_near(NBL1145, radius_m=1000, rain_mode="none", limit=100)
    for x in r["simple"]["schools"]:
        assert x["name_ar"] is None or any("؀" <= c <= "ۿ" for c in x["name_ar"])


def test_structure_geometry_and_sources():
    r = schools_near({"name": "Beit Furik"}, radius_m=1500, rain_mode="scenario", scenario_mm=50)
    assert r["ok"]
    roles = [f["properties"]["role"] for f in r["geometry"]["features"]]
    assert roles[:2] == ["query_point", "search_circle"] and roles.count("school") == len(r["simple"]["schools"])
    assert {"moe_schools", "fhi", "S", "scs_cn"} <= {s["key"] for s in r["sources"]}
    assert {"schools_2015_nablus", "school_point", "named_points"} <= {l["key"] for l in r["limitations"]}
    assert r["units"]["distance_m"].startswith("m")
    json.dumps(r, ensure_ascii=False)
