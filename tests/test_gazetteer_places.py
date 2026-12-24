"""Camps, landmarks, campuses and Arabic aliases of the gazetteer (16 Dec 2026).

The names come from PCBS (camps), OpenStreetMap (landmarks, two Arabic spellings) and GeoNames; see
mcp_server/curated_places.json and scripts/build_gazetteer.py. An ambiguous name must stay a question.
"""
import json

import pytest

import src  # noqa: F401
from mcp_server import gazetteer as gz
from mcp_server.tools.schools_near import schools_near
from mcp_server.tools.search_places import search_places
from mcp_server.tools.study_area import resolve_study_area
from src import config

pytestmark = pytest.mark.skipif(not config.GAZETTEER_PATH.exists(), reason="gazetteer not built")

BALATA_CAMP, BALATA_VILLAGE = "pcbs:11150960", "gn:284446"
ASKAR_OLD, ASKAR_NEW, ASKAR_VILLAGE = "pcbs:11150930", "pcbs:11150931", "gn:284592"
NAJAH = {"osm:w345018868", "osm:w345017904"}


def ids(q):
    r = search_places(q)
    assert r["ok"], r
    return r["simple"]["resolution"], {x["place_id"] for x in r["simple"]["results"]}


@pytest.mark.parametrize("q, expected", [
    ("مخيم بلاطة", BALATA_CAMP), ("مخيم بلاطه", BALATA_CAMP), ("مُخَيَّم بلاطة", BALATA_CAMP), ("Balata Camp", BALATA_CAMP),
    ("بلاطة البلد", BALATA_VILLAGE),
    ("رفيديا", "gn:282260"), ("رفيديا البلد", "gn:282260"), ("Rafidia", "gn:282260"),
    ("مخيم عسكر القديم", ASKAR_OLD), ("مخيم عسكر (الجديد)", ASKAR_NEW), ("عسكر البلد", ASKAR_VILLAGE),
    ("دوار الشهداء", "osm:w349104260"), ("الدوار", "osm:w349104260"), ("مخيم عين بيت الماء", "pcbs:11150880"),
])
def test_names_that_mean_one_place_resolve(q, expected):
    assert ids(q) == ("resolved", {expected})


@pytest.mark.parametrize("q, expected", [
    ("بلاطة", {BALATA_CAMP, BALATA_VILLAGE}), ("بلاطه", {BALATA_CAMP, BALATA_VILLAGE}),
    ("مخيم عسكر", {ASKAR_OLD, ASKAR_NEW}), ("عسكر", {ASKAR_OLD, ASKAR_NEW, ASKAR_VILLAGE}),
    ("جامعة النجاح", NAJAH), ("جامعه النجاح الوطنيه", NAJAH), ("An-Najah University", NAJAH),
])
def test_names_that_mean_several_places_ask(q, expected):
    assert ids(q) == ("ambiguous", expected)


def test_spelling_mistake_is_only_suggested():
    resolution, found = ids("رفيدية")
    assert resolution == "needs_confirmation" and "gn:282260" in found


def test_kinds_are_told_apart_and_filterable():
    kinds = {q: search_places(q)["simple"]["results"][0]["kind"] for q in ("مخيم بلاطة", "دوار الشهداء", "جامعة النجاح")}
    assert kinds == {"مخيم بلاطة": "refugee_camp", "دوار الشهداء": "landmark", "جامعة النجاح": "university"}
    r = search_places("بلاطة", kinds=["refugee_camp"])
    assert r["simple"]["resolution"] == "resolved" and r["simple"]["results"][0]["place_id"] == BALATA_CAMP


@pytest.mark.parametrize("place_id", [BALATA_CAMP, "osm:w349104260", "osm:w345018868"])
def test_new_places_stay_points_and_need_a_distance(place_id):
    r = resolve_study_area({"type": "place", "place_id": place_id})
    assert r["ok"] is False and r["error"]["code"] == "needs_radius"
    assert resolve_study_area({"type": "place", "place_id": place_id, "radius_m": 500})["ok"]


def test_schools_near_works_from_a_camp_and_a_landmark():
    for pid in (BALATA_CAMP, "osm:w349104260"):
        r = schools_near({"place_id": pid}, radius_m=800, rain_mode="none")
        assert r["ok"] and r["simple"]["group"]["schools_found"] > 0


def test_sources_and_locations_are_recorded():
    r = search_places("دوار الشهداء")
    assert {s["key"] for s in r["sources"]} == {"osm"} and "ODbL" in r["sources"][0]["licence"]
    t = r["technical"]["results"][0]
    assert t["source_id"] == "way/349104260" and "PCBS locality polygon 11150920" in t["location_check"]
    camp = search_places("مخيم بلاطة")
    assert {s["key"] for s in camp["sources"]} == {"pcbs_localities"}
    assert camp["technical"]["results"][0]["location_method"] == "pcbs_polygon_representative_point"


def test_curated_file_matches_the_gazetteer():
    cur = json.loads((config.ROOT / "mcp_server" / "curated_places.json").read_text(encoding="utf-8"))
    P = gz.load_index().places
    for p in cur["places"]:
        row = P.loc[p["place_id"]]
        assert (float(row.lat), float(row.lon)) == (p["lat"], p["lon"]) and p["osm"] and p["osm_name"]
    for a in cur["aliases"]:
        assert set(a["aliases"]) <= set(json.loads(P.loc[a["place_id"]].aliases)) and a["evidence"]


def test_every_camp_point_is_inside_its_pcbs_polygon_with_the_pcbs_name():
    path = config.DATA_PROCESSED / "pcbs" / "localities_pcbs.gpkg"
    if not path.exists():
        pytest.skip("PCBS polygons not present")
    import geopandas as gpd
    polys = gpd.read_file(path, layer="localities").set_index("loc_code")
    P = gz.load_index().places
    camps = P[P.kind == "refugee_camp"]
    assert len(camps) == 6 and camps.in_nablus_governorate.sum() == 4
    for r in camps.itertuples():
        poly = polys.loc[r.pcbs_code]
        assert poly.geometry.contains(gpd.points_from_xy([r.x], [r.y])[0])
        assert r.name_en == poly.name_en and set(r.name_ar) - set("() ") <= set(poly.name_ar)
