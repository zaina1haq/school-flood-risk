"""F08 (15 Dec): locating the MoE localities that GeoNames could not locate, with Basmala's verified
PCBS locality polygons (H7). Rules in scripts/build_gazetteer.py; results in docs/MCP_PART_A_FIXES.md.

Measured: 98 localities unlocated by the GeoNames rule -> 92 located by a representative point
inside their PCBS polygon (code crosswalk + at least one of their own schools inside), 6 not
located (none of their schools inside the polygon). Nablus: 3 of 3 located (26 of 26 in total).
"""
import importlib.util
import json

import geopandas as gpd
import pandas as pd
import pytest

from src import config
from mcp_server import gazetteer as gz
from mcp_server.tools.point_query import point_query
from mcp_server.tools.search_places import search_places
from mcp_server.tools.study_area import resolve_study_area

PCBS = config.DATA_PROCESSED / "pcbs" / "localities_pcbs.gpkg"
pytestmark = [pytest.mark.data,
              pytest.mark.skipif(not (config.GAZETTEER_PATH.exists() and PCBS.exists()),
                                 reason="gazetteer or PCBS locality polygons not present")]
NOT_LOCATED = {"100635", "10195", "201075", "301645", "301830", "502680"}


@pytest.fixture(scope="module")
def gaz():
    return pd.read_csv(config.GAZETTEER_PATH, dtype={"pcbs_code": str, "source_id": str})


@pytest.fixture(scope="module")
def report():
    return json.loads(config.GAZETTEER_PATH.with_suffix(".json").read_text(encoding="utf-8"))


def test_counts_west_bank_and_nablus(gaz, report):
    loc = gaz[gaz.kind == "locality"]
    assert len(loc) == 422
    assert loc.location_method.value_counts().to_dict() == {"geonames_point": 324,
                                                            "pcbs_polygon_representative_point": 92}
    assert loc.location_method.isna().sum() == 6 and set(loc[loc.location_method.isna()].source_id) == NOT_LOCATED
    p = report["pcbs_locations"]
    assert p["used"] and p["unlocated_by_geonames_rule"] == 98 and p["located"] == 92
    assert set(p["not_located"]) == NOT_LOCATED
    nab = loc[loc.adm2_pcode == config.NABLUS_ADM2_PCODE]
    assert len(nab) == 26 and nab.location_method.notna().all()
    assert (nab.location_method == "pcbs_polygon_representative_point").sum() == 3


def test_every_pcbs_point_is_inside_its_polygon_and_has_a_school_inside(gaz):
    polys = gpd.read_file(PCBS, layer="localities").set_index("loc_code")
    assert polys.crs.to_epsg() == 28191 and polys.is_valid.all()
    schools = gpd.read_file(config.DATA_RAW / "schools_moe2015" / "schools_WB.shp").to_crs(config.CRS)
    # MoE localities (the PCBS camps added on 16 Dec are checked in test_gazetteer_places.py)
    rows = gaz[(gaz.kind == "locality") & (gaz.location_method == "pcbs_polygon_representative_point")]
    assert len(rows) == 92
    for r in rows.itertuples():
        code = r.linked_to.removeprefix("pcbs:")
        assert code.endswith(r.source_id)                                   # code crosswalk (last 6 digits)
        poly = polys.at[code, "geometry"]
        assert poly.contains(gpd.points_from_xy([r.x], [r.y])[0])
        assert schools[schools.locid == r.source_id].within(poly).any()


def test_names_are_not_invented(gaz):
    # MoE localities (the PCBS camps added on 16 Dec are checked in test_gazetteer_places.py)
    rows = gaz[(gaz.kind == "locality") & (gaz.location_method == "pcbs_polygon_representative_point")]
    assert len(rows) == 92
    polys = gpd.read_file(PCBS, layer="localities").set_index("loc_code")
    # Arabic name = MoE source name, also when the source has none (9 localities: no name in the MoE list;
    # their official PCBS Arabic name is only a search alias, never presented as the MoE name)
    assert (rows.name_ar.fillna("") == rows.locality_name.fillna("")).all()
    assert rows.name_ar.isna().sum() == 9
    for r in rows.itertuples():
        assert r.name_en == polys.at[r.linked_to.removeprefix("pcbs:"), "name_en"]   # official PCBS English name
    assert (rows.name_en_source == "PCBS locality polygons (hub)").all()


def test_beita_is_located_but_not_merged_with_geonames():
    r = search_places("بيتا", kinds=["locality"])
    t = r["technical"]["results"][0]
    assert t["pcbs_code"] == "151215" and t["geometry_type"] == "named_point"
    assert t["location_method"] == "pcbs_polygon_representative_point" and t["linked_to"] == "pcbs:11151215"
    assert "not a settlement centre" in t["notes"] and "inside PCBS polygon 11151215" in t["location_check"]
    assert "not the town centre" in r["simple"]["results"][0]["what_it_is_en"]
    keys = {s["key"] for s in r["sources"]}
    assert "pcbs_localities" in keys and "geonames" not in keys
    both = search_places("Beita")
    ids = [x["place_id"] for x in both["simple"]["results"]]
    assert both["simple"]["resolution"] == "ambiguous" and "loc:151215" in ids and len(set(ids)) == len(ids) >= 2


def test_unresolved_locality_stays_unlocated_with_its_reason(gaz):
    r = gaz[(gaz.kind == "locality") & (gaz.source_id == "502680")].iloc[0]        # بيت عنون
    assert r.geometry_type == "unlocated" and pd.isna(r.x) and pd.isna(r.lat)
    assert r.location_check.startswith("0 of 7 schools") and "PCBS polygon not used" in r.notes
    res = resolve_study_area({"type": "place", "place_id": "loc:502680", "radius_m": 500})
    assert res["error"]["code"] == "data_unavailable"


def test_pcbs_located_locality_works_in_the_tools():
    r = resolve_study_area({"type": "place", "place_id": "loc:151215", "radius_m": 500})
    assert r["ok"] and r["technical"]["cells"] > 0 and r["technical"]["radius_m"] == 500
    assert "pcbs_localities" in {s["key"] for s in r["sources"]}
    assert "named_points" in [l["key"] for l in r["limitations"]]
    assert resolve_study_area({"type": "place", "place_id": "loc:151215"})["error"]["code"] == "needs_radius"
    p = point_query({"place_id": "loc:151215"}, rain_mode="scenario", scenario_mm=80)
    assert p["ok"] and p["simple"]["governorate_en"] == "Nablus"


def test_builder_without_pcbs_files_falls_back(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("build_gazetteer", config.ROOT / "scripts" / "build_gazetteer.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "PCBS_LOCALITIES_PATH", tmp_path / "missing.gpkg")
    out, rep = m._pcbs_locations([], None, None)
    assert out == {} and rep["used"] is False


def test_index_loads_new_columns():
    ix = gz.load_index()
    assert {"location_method", "location_check", "name_en_source"} <= set(ix.places.columns)
