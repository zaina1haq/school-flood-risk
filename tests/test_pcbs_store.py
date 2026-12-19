"""PCBS values from PostgreSQL (mcp_server/pcbs_store.py): same numbers as the CSV, and never a silent fallback.

Tests with `live` need the local database and are skipped without it; the others use no database.
"""
import json

import pandas as pd
import pytest

from src import config, pcbs
from src.model_cache import client_env
from mcp_server import data, pcbs_store
from mcp_server import vector_store as V
from mcp_server.tools.library_tools import pcbs_indicator

pytestmark = pytest.mark.skipif(not config.PCBS_INDICATORS_PATH.exists(), reason="project data not on this machine")
CASES = [("population_census", "قريوت", "2017"), ("population_census", "قريوت", None), ("schools_all_authorities", "1115", "2024/2025"),
         ("schools_all_authorities", "1115", "2024"), ("population_estimate", "11151215", "2026"), ("schools_private", "WB", None),
         ("schools_government", "قريوت", None), ("population_census", "نابلس", "1999"), ("no_such_indicator", "1115", None),
         ("population_census", "لا يوجد مكان كهذا", None), ("schools_all_authorities", {"type": "polygon"}, None), (None, None, None)]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for k in ("SFR_PCBS_BACKEND", "SFR_PCBS_FALLBACK"):
        monkeypatch.delenv(k, raising=False)
    V.POSTGIS.close()
    V.POSTGIS.failed_until = 0.0
    yield
    V.POSTGIS.close()
    V.POSTGIS.failed_until = 0.0


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setenv("SFR_PCBS_BACKEND", "postgres")
    _, info = pcbs_store.table("population_census")
    if info["used"] != "postgres":
        pytest.skip(f"the PCBS tables are not available here: {info['fallback_reason']}")


def store(r):
    return (r.get("technical") or (r.get("error") or {}).get("details"))["statistics_store"]


def without_store(r):
    r = json.loads(json.dumps(r))
    (r.get("technical") or r["error"]["details"]).pop("statistics_store")
    r["warnings"] = [w for w in r.get("warnings") or [] if w != V.FALLBACK_WARNING]
    return r


def broken(monkeypatch, reason="no_connection"):
    def fail(sql, params):
        raise V.StoreUnavailable(reason)
    monkeypatch.setattr(V.POSTGIS, "query", fail)
    monkeypatch.setenv("SFR_PCBS_BACKEND", "postgres")


def test_the_csv_is_the_default_and_is_named():
    r = pcbs_indicator("population_census", "قريوت", "2017")
    assert r["simple"]["value"] == 2560 and store(r) == {"requested": "files", "used": "files", "fallback_reason": None}


@pytest.mark.parametrize("case", CASES, ids=str)
def test_fallback_gives_the_same_answer_and_says_so(monkeypatch, case):
    expected = pcbs_indicator(*case)
    broken(monkeypatch)
    r = pcbs_indicator(*case)
    if case[0] is None or r["ok"]:
        assert V.FALLBACK_WARNING in r["warnings"]
    assert store(r) == {"requested": "postgres", "used": "files", "fallback_reason": "no_connection"}
    assert without_store(r) == without_store(expected)


def test_without_fallback_nothing_is_answered_from_the_file(monkeypatch):
    broken(monkeypatch)
    monkeypatch.setenv("SFR_PCBS_FALLBACK", "none")
    with pytest.raises(data.DataUnavailable, match="no_connection"):
        pcbs_indicator("population_census", "قريوت", "2017")


@pytest.mark.parametrize("ready, reason", [(("0" * 64, 8), "database_copy_is_out_of_date"), ((None, 0), "pcbs_tables_are_empty")])
def test_an_old_or_empty_copy_is_not_used(monkeypatch, ready, reason):
    monkeypatch.setattr(V.POSTGIS, "query", lambda sql, params: [ready])
    monkeypatch.setenv("SFR_PCBS_BACKEND", "postgres")
    assert store(pcbs_indicator("population_census", "قريوت", "2017"))["fallback_reason"] == reason


def test_wrong_settings_are_an_error(monkeypatch):
    monkeypatch.setenv("SFR_PCBS_BACKEND", "excel")
    with pytest.raises(data.DataUnavailable):
        pcbs_indicator("population_census", "قريوت", "2017")


def test_the_settings_reach_the_server():
    env = client_env(environ={"SFR_MODEL_CACHE": "x", "SFR_PCBS_BACKEND": "postgres", "SFR_PCBS_FALLBACK": "none"})
    assert env["SFR_PCBS_BACKEND"] == "postgres" and env["SFR_PCBS_FALLBACK"] == "none"


def test_live_every_value_equals_the_csv(live):
    """All 8,221 rows, all columns, exact numbers; empty stays empty."""
    key = ["indicator", "geography_code", "period"]
    t, info = pcbs_store.table(None)
    a, b = pcbs.load_indicators().set_index(key).sort_index(), t.set_index(key).sort_index()
    assert info["used"] == "postgres" and a.index.equals(b.index) and len(b) == 8221 and int(b["value"].isna().sum()) == 56
    named = b.index.get_level_values("geography_code") != "12410000"     # Jerusalem J1 has no crosswalk row and cannot be asked by name
    for c in a.columns:
        x, y = (a[c], b[c]) if not c.startswith("geography_name") else (a[c][named], b[c][named])
        assert ((x == y) | (x.isna() & y.isna())).all(), c


@pytest.mark.parametrize("case", CASES, ids=str)
def test_live_whole_answers_are_identical(live, monkeypatch, case):
    r = pcbs_indicator(*case)
    assert store(r) == {"requested": "postgres", "used": "postgres", "fallback_reason": None}
    monkeypatch.setenv("SFR_PCBS_BACKEND", "files")
    assert without_store(r) == without_store(pcbs_indicator(*case))


def test_live_values_really_come_from_the_database(live, monkeypatch):
    """With the CSV reader switched off, the tool still answers."""
    def no_file(*a, **k):
        raise AssertionError("the CSV was read")
    monkeypatch.setattr(pcbs, "load_indicators", no_file)
    assert pcbs_indicator("population_census", "قريوت", "2017")["simple"]["value"] == 2560
    assert isinstance(pcbs_store.table("population_census")[0], pd.DataFrame)
