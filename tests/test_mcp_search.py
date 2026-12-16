"""Tests for MCP Part A step A2: name normalisation, gazetteer matching, `search_places`.

Two groups:
- rules on a small hand-made gazetteer (always run, no data needed);
- the real gazetteer built by scripts/build_gazetteer.py (skipped if it was not built).
"""
import json

import pandas as pd
import pytest

from src import config
from mcp_server import gazetteer as gz
from mcp_server.tools.search_places import search_places

HAVE_GAZ = config.GAZETTEER_PATH.exists()
needs_gaz = pytest.mark.skipif(not HAVE_GAZ, reason="gazetteer not built (scripts/build_gazetteer.py)")


# ------------------------------------------------------------------ normalisation
@pytest.mark.parametrize("a, b", [
    ("الخليل", "خليل"), ("Al-Khalil", "Khalil"), ("al Khalil", "KHALIL"),
    ("أريحا", "اريحا"), ("إذنا", "اذنا"), ("آمنة", "امنه"), ("بيتا", "بيتا"),
    ("قلقيلية", "قلقيليه"), ("مَدْرَسَة", "مدرسه"), ("نابـــلس", "نابلس"),
    ("Ya'bad", "Yabad"), ("Ya‘bad", "yabad"), ("Bayt Fūrīk", "bayt furik"), ("Ḩuwwārah", "huwwarah"),
    ("رام الله والبيرة", "رام الله وبيرة"), ("jenin sec. girls", "jenin secondary girls"),
    ("مدرسة ١٢", "مدرسه 12"),
])
def test_normalize_makes_spellings_equal(a, b):
    assert gz.normalize(a) == gz.normalize(b)


def test_normalize_keeps_different_names_different():
    assert gz.normalize("بيتا") != gz.normalize("بيت")
    assert gz.normalize("Gaza") != gz.normalize("Jaba")
    assert gz.normalize(None) == "" and gz.normalize(float("nan")) == ""


def test_skeleton_links_transliterations_only():
    assert gz.skeleton(gz.normalize("Nablus")) == gz.skeleton(gz.normalize("Nabulus")) == "nbls"
    assert gz.skeleton(gz.normalize("Qalqilya")) == gz.skeleton(gz.normalize("Kalkilia"))
    assert gz.skeleton(gz.normalize("نابلس")) == ""          # Arabic: no skeleton
    assert gz.skeleton("ab") == ""                             # too short to be safe


# ------------------------------------------------------------------ matching rules (hand-made gazetteer)
def _toy():
    rows = [
        dict(place_id="gov:A", kind="governorate", name_ar="نابلس", name_en="Nablus", aliases="[]",
             in_study_area=True, hidden=False, adm2_pcode="A"),
        dict(place_id="gn:1", kind="populated_place", name_ar="نابلس", name_en="Nablus", aliases='["Nabulus"]',
             in_study_area=True, hidden=False, adm2_pcode="A"),
        dict(place_id="loc:1", kind="locality", name_ar="جبع", name_en="Jaba", aliases="[]",
             in_study_area=True, hidden=False, adm2_pcode="A"),
        dict(place_id="loc:2", kind="locality", name_ar="جبع", name_en="Jaba", aliases="[]",
             in_study_area=True, hidden=False, adm2_pcode="B"),
        dict(place_id="gn:2", kind="populated_place", name_ar="بيت فوريك", name_en="Bayt Furik", aliases='["Beit Furik"]',
             in_study_area=True, hidden=False, adm2_pcode="A"),
        dict(place_id="gn:3", kind="populated_place", name_ar="حوارة", name_en="Huwwara", aliases="[]",
             in_study_area=True, hidden=True, adm2_pcode="A"),
    ]
    df = pd.DataFrame(rows).set_index("place_id", drop=False)
    return gz.build_index(df)


def test_one_exact_match_resolves():
    r = gz.search(_toy(), "beit furik")
    assert r["resolution"] == "resolved" and [m["place_id"] for m in r["matches"]] == ["gn:2"]


def test_same_name_is_ambiguous_and_governorate_first():
    r = gz.search(_toy(), "Nablus")
    assert r["resolution"] == "ambiguous" and [m["place_id"] for m in r["matches"]] == ["gov:A", "gn:1"]
    r = gz.search(_toy(), "جبع")
    assert r["resolution"] == "ambiguous" and len(r["matches"]) == 2


def test_filter_by_governorate_removes_ambiguity():
    r = gz.search(_toy(), "جبع", adm2_pcode="B")
    assert r["resolution"] == "resolved" and r["matches"][0]["place_id"] == "loc:2"


def test_uncertain_matches_are_never_resolved():
    for q in ("Naplus", "Furik", "Beit Furiq"):                # variant / word / fuzzy
        r = gz.search(_toy(), q)
        assert r["resolution"] == "needs_confirmation", q
        assert all(m["match_type"] != "exact" for m in r["matches"])


def test_prefix_mode_and_unknown_and_hidden():
    r = gz.search(_toy(), "بيت", prefix_only=True)
    assert r["resolution"] == "suggestions" and r["matches"][0]["place_id"] == "gn:2"
    assert gz.search(_toy(), "xyzzy")["resolution"] == "not_found"
    assert gz.search(_toy(), "حوارة")["resolution"] == "not_found"            # hidden duplicate
    assert gz.search(_toy(), "حوارة", include_hidden=True)["resolution"] == "resolved"


# ------------------------------------------------------------------ input validation (no data needed)
@pytest.mark.parametrize("kwargs", [
    dict(query=""), dict(query="   "), dict(query=None), dict(query="x" * 101),
    dict(query="Nablus", mode="fast"), dict(query="Nablus", kinds=["city"]), dict(query="Nablus", kinds=[]),
    dict(query="Nablus", limit=0), dict(query="Nablus", limit=51), dict(query="Nablus", limit="5"),
    dict(query="Nablus", limit=True),
])
def test_invalid_inputs(kwargs):
    r = search_places(**kwargs)
    assert r["ok"] is False and r["error"]["code"] == "invalid_input"


def test_missing_gazetteer_is_reported(tmp_path):
    r = search_places("Nablus", gazetteer_path=tmp_path / "none.csv")
    assert r["ok"] is False and r["error"]["code"] == "data_unavailable"


# ------------------------------------------------------------------ real gazetteer
@pytest.fixture(scope="module")
def ix():
    return gz.load_index()


@needs_gaz
def test_gazetteer_contents_and_report(ix):
    P = ix.places
    counts = P.kind.value_counts().to_dict()
    assert counts == {"school": 2359, "populated_place": 1272, "locality": 422, "governorate": 17,
                      "refugee_camp": 6, "university": 2, "landmark": 1}     # camps and landmarks added 16 Dec
    assert P.place_id.is_unique
    assert ix.meta["counts"]["geonames_P"] == 1272 and ix.meta["geonames_manifest"]["licence"].startswith("CC BY 4.0")
    # never invented: an unlocated locality has no coordinates; every locality keeps its MoE code
    loc = P[P.kind == "locality"]
    assert loc.pcbs_code.str.len().gt(0).all()
    unl = loc[loc.geometry_type == "unlocated"]
    assert unl.lat.isna().all() and (unl.link_status != "linked").all()
    linked = loc[loc.link_status == "linked"]
    assert linked.lat.notna().all() and (linked.link_distance_m <= 3000).all()
    # every linked GeoNames place is hidden and points back to its locality
    for _, L in linked.iterrows():
        g = P.loc[L.linked_to]
        assert g.hidden is True and g.linked_to == L.place_id
    # GeoNames kept unaltered: feature codes preserved, settlements included
    assert (P[P.kind == "populated_place"].fcode == "STLMT").sum() == 193
    # every governorate has Arabic and English names; Gaza is outside the study area
    gov = P[P.kind == "governorate"]
    assert gov.name_ar.str.len().gt(0).all() and gov.name_en.str.len().gt(0).all()
    assert gov.set_index("adm2_pcode").loc["PSE.002.002", "in_study_area"] is False
    assert gov.set_index("adm2_pcode").loc["PSE.001.004", "in_study_area"] is True


@needs_gaz
def test_primary_schools_keep_their_ids_and_location(ix):
    s = ix.places[ix.places.school_id == "NBL-1145"].iloc[0]
    assert s.kind == "school" and s.in_nablus_governorate is True and s.in_study_area is True
    from src.grid import cell_of
    row, col = cell_of(s.x, s.y)
    assert (int(row), int(col)) == (365, 356)                  # QGIS §5.1 cell of NBL-1145


@needs_gaz
@pytest.mark.parametrize("q", ["نابلس", "Nablus", "Nabulus", "nablus"])
def test_nablus_asks_governorate_or_city(q):
    r = search_places(q)
    assert r["ok"] and r["simple"]["resolution"] == "ambiguous"
    ids = [x["place_id"] for x in r["simple"]["results"]]
    assert ids[0] == "gov:PSE.001.004" and len(ids) == 2
    assert r["simple"]["results"][0]["what_it_is_en"].startswith("area with a boundary")
    assert r["simple"]["results"][1]["what_it_is_en"].startswith("a point without a boundary")


@needs_gaz
@pytest.mark.parametrize("q, expected", [
    ("بيت فوريك", "gn:284339"), ("Beit Furik", "gn:284339"), ("Bayt Furik", "gn:284339"),
    ("سبسطية", "gn:282108"), ("Sebastia", "gn:282108"), ("Sabastiya", "gn:282108"),
    ("NBL-1145", None),
])
def test_arabic_english_and_spelling_variants_resolve(q, expected):
    r = search_places(q)
    assert r["ok"] and r["simple"]["resolution"] == "resolved", r["simple"]
    res = r["simple"]["results"][0]
    if expected:
        assert res["place_id"] == expected and res["governorate_en"] == "Nablus"
    else:
        assert res["kind"] == "school" and r["technical"]["results"][0]["school_id"] == "NBL-1145"


@needs_gaz
def test_same_name_in_two_governorates_and_filter():
    r = search_places("جبع")
    assert r["simple"]["resolution"] == "ambiguous"
    govs = {x["governorate_en"] for x in r["simple"]["results"]}
    assert {"Jenin", "Jerusalem"} <= govs
    r = search_places("جبع", governorate="Jenin")
    assert r["simple"]["resolution"] == "resolved" and r["simple"]["results"][0]["governorate_en"] == "Jenin"
    r = search_places("جبع", governorate="Atlantis")
    assert r["ok"] is False and r["error"]["code"] == "invalid_input"


@needs_gaz
def test_misspelling_is_suggested_not_accepted():
    r = search_places("Naplus")
    assert r["ok"] and r["simple"]["resolution"] == "needs_confirmation"
    assert all(x["certain"] is False for x in r["simple"]["results"])
    assert "gn:282615" in [x["place_id"] for x in r["simple"]["results"]]


@needs_gaz
def test_unknown_place():
    r = search_places("Xqzzyville")
    assert r["ok"] is False and r["error"]["code"] == "unknown_place" and r["error"]["message_ar"]


@needs_gaz
def test_outside_coverage_is_flagged():
    r = search_places("غزة", kinds=["governorate"])
    res = r["simple"]["results"][0]
    assert res["in_study_area"] is False and "outside the study area" in res["what_it_is_en"]
    assert "some_results_outside_coverage" in r["warnings"]


@needs_gaz
def test_locality_without_verified_location_is_honest():
    # F08 (15 Dec): بيتا now has a PCBS polygon point; بيت عنون is one of the 6 still unlocated
    r = search_places("بيت عنون", kinds=["locality"])
    res, tech = r["simple"]["results"][0], r["technical"]["results"][0]
    assert tech["pcbs_code"] == "502680" and tech["geometry_type"] == "unlocated"
    assert tech["lat"] is None and tech["lon"] is None
    assert "some_results_without_location" in r["warnings"]
    assert r["geometry"]["features"] == []                     # nothing to draw, nothing invented


@needs_gaz
def test_autocomplete_returns_prefix_suggestions():
    r = search_places("بيت ف", mode="autocomplete", limit=5)
    assert r["ok"] and r["simple"]["resolution"] == "suggestions"
    assert all(t["match_type"] == "prefix" for t in r["technical"]["results"])
    assert any(x["name_ar"] == "بيت فوريك" for x in r["simple"]["results"])


@needs_gaz
def test_result_structure_sources_and_geometry():
    r = search_places("Beit Furik")
    assert r["ok"] and r["schema_version"] == "1.0" and r["disclaimer"]["ar"]
    assert {s["key"] for s in r["sources"]} == {"geonames"}
    assert "2026-12-13" in r["sources"][0]["date"]
    assert [l["key"] for l in r["limitations"]] == ["named_points"]
    f = r["geometry"]["features"][0]
    lon, lat = f["geometry"]["coordinates"]
    assert 34.8 < lon < 35.6 and 31.3 < lat < 32.6               # WGS84 order: lon, lat
    json.dumps(r, ensure_ascii=False)


@needs_gaz
def test_search_is_fast_enough(ix):
    import time
    t = time.perf_counter()
    for q in ("نابلس", "Beit Furik", "Naplus", "بيت"):
        gz.search(ix, q)
    assert time.perf_counter() - t < 2.0


@needs_gaz
def test_school_without_pcbs_code_is_reported_not_invented(ix):
    P = ix.places
    no_code = P[(P.kind == "school") & (P.pcbs_code.fillna("") == "")]
    assert len(no_code) == 247 == ix.meta["counts"]["schools_without_pcbs_code"]
    assert no_code.notes.str.contains("no PCBS locality code").all()
    s = no_code[no_code.school_id == "NBL-1145"].iloc[0]                 # Nablus city school, no code
    r = search_places("NBL-1145")
    t = r["technical"]["results"][0]
    assert t["pcbs_code"] is None and "no PCBS locality code" in t["notes"]
    assert s.place_id == r["simple"]["results"][0]["place_id"]
