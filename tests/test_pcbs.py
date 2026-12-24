"""Tests for src/pcbs.py with a small synthetic table, then checks on the real PCBS files."""
import numpy as np
import pandas as pd
import pytest

from src import config, pcbs

SRC = {"source_title": "T", "source_url": "u", "accessed": "2026-12-14", "unit": "schools", "note": "",
       "indicator_label_en": "e", "indicator_label_ar": "a"}


def _row(ind, level, code, ar, en, period, value, dtype="administrative"):
    return {"indicator": ind, "geography_level": level, "geography_code": code, "geography_name_ar": ar,
            "geography_name_en": en, "period": period, "value": value, "data_type": dtype, **SRC}


@pytest.fixture
def table():
    return pd.DataFrame([
        _row("schools_all_authorities", "governorate", "1115", "نابلس", "Nablus", "2023/2024", 340.0),
        _row("schools_all_authorities", "governorate", "1115", "نابلس", "Nablus", "2024/2025", 347.0),
        _row("schools_all_authorities", "region", "GS", "قطاع غزة", "Gaza Strip", "2022/2023", 796.0),
        _row("schools_all_authorities", "region", "GS", "قطاع غزة", "Gaza Strip", "2023/2024", np.nan),
        _row("population_estimate", "locality", "11150920", "نابلس", "Nablus", "2026", 184152.0, "projection"),
        _row("population_estimate", "locality", "11151215", "بيتا", "Beita", "2026", 13711.0, "projection"),
    ])


@pytest.fixture
def crosswalk():
    cols = ["geography_level", "pcbs_code", "pcbs_name_ar", "pcbs_name_en", "codab_pcode", "codab_srcid",
            "codab_name", "parent_code", "moe_locid", "moe_locname", "match_method", "note"]
    rows = [["governorate", "1115", "نابلس", "Nablus", "PSE.001.004", "PS0115", "Nablus", "WB", "", "", "code", ""],
            ["locality", "11150920", "نابلس", "Nablus", "PSE.001.004", "PS0115", "Nablus", "1115", "", "", "code", ""],
            ["locality", "11151215", "بيتا", "Beita", "PSE.001.004", "PS0115", "Nablus", "1115", "151215", "بيتا", "code", ""]]
    return pd.DataFrame(rows, columns=cols)


def q(table, crosswalk, *a, **k):
    return pcbs.indicator(*a, table=table, crosswalk=crosswalk, **k)


@pytest.mark.parametrize("geo", ["1115", "نابلس", "Nablus", "PSE.001.004", "ps0115", "nablus "])
def test_governorate_by_code_or_name(table, crosswalk, geo):
    r = q(table, crosswalk, "schools_all_authorities", geo)
    assert r["status"] == "ok" and r["value"] == 347.0 and r["period"] == "2024/2025"
    assert r["geography_level"] == "governorate" and r["source_url"] and r["data_type"] == "administrative"


def test_period_and_start_year(table, crosswalk):
    assert q(table, crosswalk, "schools_all_authorities", "1115", "2023/2024")["value"] == 340.0
    assert q(table, crosswalk, "schools_all_authorities", "1115", "2023")["value"] == 340.0
    r = q(table, crosswalk, "schools_all_authorities", "1115", "2010/2011")
    assert r["status"] == "unavailable_period" and "2024/2025" in r["available_periods"]


def test_same_name_resolved_by_published_level(table, crosswalk):
    """'نابلس' is a governorate and a city: the level PCBS publishes the indicator for decides."""
    assert q(table, crosswalk, "population_estimate", "نابلس")["geography_code"] == "11150920"
    assert q(table, crosswalk, "schools_all_authorities", "نابلس")["geography_code"] == "1115"


def test_moe_locality_code_and_diacritics(table, crosswalk):
    assert q(table, crosswalk, "population_estimate", "151215")["geography_name_en"] == "Beita"
    assert q(table, crosswalk, "population_estimate", "بِيتا")["value"] == 13711.0


def test_drawn_area_is_incompatible(table, crosswalk):
    r = q(table, crosswalk, "population_estimate", {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]})
    assert r["status"] == "incompatible_geography" and r["published_levels"] == ["locality"]
    assert "message_ar" in r and "value" not in r


def test_locality_asked_for_governorate_indicator_is_flagged_not_divided(table, crosswalk):
    r = q(table, crosswalk, "schools_all_authorities", "بيتا")
    assert r["status"] == "incompatible_geography" and "value" not in r
    assert r["parent"]["code"] == "1115" and r["parent"]["name_en"] == "Nablus"


def test_dotdot_and_latest_published(table, crosswalk):
    r = q(table, crosswalk, "schools_all_authorities", "Gaza Strip")
    assert r["status"] == "ok" and r["period"] == "2022/2023" and "2023/2024" in r["note"]
    assert q(table, crosswalk, "schools_all_authorities", "GS", "2023/2024")["status"] == "not_available_in_source"


def test_unknowns(table, crosswalk):
    assert q(table, crosswalk, "rainfall", "1115")["status"] == "unknown_indicator"
    assert q(table, crosswalk, "population_estimate", "Atlantis")["status"] == "unknown_geography"


# --- real files (data/processed/pcbs, built by scripts/import_pcbs.py) -------------------------------

needs_pcbs = pytest.mark.skipif(not config.PCBS_INDICATORS_PATH.exists(), reason="PCBS files not built")


@needs_pcbs
@pytest.mark.parametrize("ind, geo, period, expected", [
    ("schools_all_authorities", "نابلس", "2024/2025", 347),      # PCBS schools table (also results/school_counts_nablus.csv)
    ("schools_all_authorities", "Nablus", "2014/2015", 303),
    ("schools_government", "Nablus", "2024/2025", 282),
    ("schools_unrwa", "Nablus", "2024/2025", 15),
    ("schools_private", "Nablus", "2024/2025", 50),
    ("schools_all_authorities", "West Bank", "2024/2025", 2474),
    ("population_census", "11151215", "2017", 11682),            # Beita, 2017 census
])
def test_real_values(ind, geo, period, expected):
    assert pcbs.indicator(ind, geo, period)["value"] == expected


@needs_pcbs
def test_real_authorities_add_up():
    for period in ("2014/2015", "2024/2025"):
        parts = [pcbs.indicator(f"schools_{a}", "1115", period)["value"] for a in ("government", "unrwa", "private")]
        assert sum(parts) == pcbs.indicator("schools_all_authorities", "1115", period)["value"]


@needs_pcbs
def test_real_crosswalk_complete():
    cw = pcbs.load_crosswalk()
    gov = cw[cw["geography_level"] == "governorate"]
    assert len(gov) == 16 and gov["codab_pcode"].str.match(r"PSE\.00[12]\.\d{3}").all()
    assert (gov["codab_srcid"].str[-2:] == gov["pcbs_code"].str[-2:]).all()
    loc = cw[cw["geography_level"] == "locality"]
    assert loc["pcbs_code"].is_unique and loc["pcbs_code"].str.fullmatch(r"\d{8}").all()
    assert (loc["pcbs_code"].str[:4] == loc["parent_code"]).all()


@needs_pcbs
def test_nbl_1071_locality_decision():
    """NBL-1071 locality rule (docs/DATA_DICTIONARY.md): the only school whose sources differ; statistics use the PCBS boundary
    (al-Tawil), the Ministry label (Aqraba) is kept beside it, nothing is moved between geographies."""
    s = pd.read_csv(config.PCBS_SCHOOL_LOCALITY_PATH, dtype=str, keep_default_na=False)
    differ = s[s["method"] == "polygon and MoE code DISAGREE: review"]
    assert differ["school_id"].tolist() == ["NBL-1071"]
    r = differ.iloc[0]
    assert r["pcbs_loc_code"] == "11151311" and r["moe_locid"] == "151270" and r["moe_locname"] == "عقربا"
    assert pcbs.school_locality("NBL-1071")["loc_code"] == "11151311"

@needs_pcbs
def test_real_every_school_has_a_locality():
    s = pd.read_csv(config.PCBS_SCHOOL_LOCALITY_PATH, dtype=str, keep_default_na=False)
    assert len(s) == 323 and s["school_id"].is_unique
    assert (s["pcbs_loc_code"].str.len() == 8).all()          # every school matched or ...
    assert set(s["method"]) <= {"polygon and MoE code agree", "polygon (no MoE code)",
                                "polygon and MoE code DISAGREE: review"}   # ... flagged for review
    agree = s[s["moe_locid"] != ""]
    assert (agree["method"] != "polygon (no MoE code)").all()


def test_published_levels_for_the_database():
    """sfr.indicator_level (17 Dec): the database refuses a PCBS value at a level PCBS does not publish."""
    pytest.importorskip("geopandas")
    from src import config, postgis_load
    if not (config.PCBS_INDICATORS_PATH.exists() and config.SCHOOLS_PRIMARY_PATH.exists() and config.GAZETTEER_PATH.exists()):
        pytest.skip("project data not on this machine")
    t = postgis_load.frames(pcbs=True)
    assert postgis_load.problems(t) == []
    levels = {(r.indicator, r.geography_level) for r in t["indicator_level"].itertuples()}
    schools = {f"schools_{a}" for a in ("all_authorities", "government", "unrwa", "private")}
    population = {"population_census", "population_census_males", "population_census_females", "population_estimate"}
    assert levels == {(i, lv) for i in schools for lv in ("country", "region", "governorate")} | {(i, "locality") for i in population}
    assert len(t["indicator_value"]) == 8221 and t["indicator_value"].value.isna().sum() == 56


@pytest.mark.parametrize("indicator, value, text, scope", [
    ("schools_all_authorities", 347, "، محافظة نابلس، ", "للمحافظة كلها، وليست لمدينة"),
    ("population_census", 156906, "، نابلس (تجمع سكاني)، ", "فقط، وليست للمحافظة")])
def test_arabic_text_names_the_level_of_the_value(indicator, value, text, scope):
    """'نابلس' is a governorate and a city: the Arabic answer says which one the PCBS value is for."""
    from mcp_server.tools.library_tools import pcbs_indicator
    s = pcbs_indicator(indicator, "نابلس")["simple"]
    assert s["value"] == value and text in s["message_ar"] and scope in s["message_ar"]
    assert s["geography_name_ar"] == "نابلس" and s["geography_label_ar"] in text
