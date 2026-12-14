"""Tests for MCP Part A step A1: result format, glossary, data access, forecast selection.

Reference values come from the validated pipeline and QGIS validation (docs/QGIS_VALIDATION.md):
FHI class cell counts 43,425 / 84,800 / 158,312 / 205,640 / 69,849; uniform 80 mm mean Q 5.343.
Forecast runs on disk: model run 2026-12-11 06 UTC for local day 2026-12-12, and
2026-12-12 06 UTC for 2026-12-13 (both produced by notebooks 04/05).
"""
import json
import os
import shutil
from datetime import datetime, timezone

import numpy as np
import pytest

from src import config
from mcp_server import data, responses
from mcp_server.glossary import TERMS, describe

RUN12 = "ecmwf_ifs_2026121106_req20261211T1540Z"
RUN13 = "ecmwf_ifs_2026121206_req20261212T1220Z"
HAVE_RUNS = (config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif").exists() and \
            (config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121206_for20261213.tif").exists()
needs_runs = pytest.mark.skipif(not HAVE_RUNS, reason="forecast runs of 12/13 Dec not on this machine")


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fresh_caches():
    data.clear_caches()
    yield
    data.clear_caches()


# ------------------------------------------------------------------ result format and glossary
def test_ok_result_has_every_block():
    r = responses.ok("t", {"a": 1}, {"x": 1}, {"y": np.float64(2.5)}, units={"y": "mm"},
                     fields=["Q_mm", "not_a_term"], limitations=["no_routing"],
                     sources=[responses.source("fhi")])
    for k in ("ok", "tool", "schema_version", "query", "simple", "technical", "units", "fields",
              "warnings", "limitations", "disclaimer", "sources", "crs", "geometry"):
        assert k in r
    assert r["ok"] is True and r["technical"]["y"] == 2.5 and isinstance(r["technical"]["y"], float)
    assert set(r["fields"]) == {"Q_mm"}                        # unknown terms are skipped, not invented
    assert r["limitations"][0]["key"] == "no_routing" and r["limitations"][0]["ar"]
    assert "not an official flood warning" in r["disclaimer"]["en"]
    assert "does not guarantee" in r["disclaimer"]["en"] and r["disclaimer"]["ar"]
    json.dumps(r, ensure_ascii=False)                          # JSON-safe


def test_error_result_and_unknown_codes():
    e = responses.error("t", "no_data", "en", "ar", query={"lat": 1})
    assert e["ok"] is False and e["error"]["code"] == "no_data" and e["disclaimer"]
    with pytest.raises(KeyError):
        responses.error("t", "made_up_code", "en", "ar")
    with pytest.raises(KeyError):
        responses.ok("t", {}, {}, {}, limitations=["made_up_limitation"])


def test_clean_turns_nan_into_none():
    assert responses.clean({"a": float("nan"), "b": [np.int64(3), np.inf]}) == {"a": None, "b": [3, None]}


def test_glossary_is_complete_and_bilingual():
    for term, t in TERMS.items():
        for k in ("name_en", "name_ar", "plain_en", "plain_ar"):
            assert t[k].strip(), (term, k)
        assert "unit" in t
    assert describe(["Ia_mm"])["Ia_mm"]["unit"] == "mm"


def test_every_limitation_is_bilingual():
    for k, v in responses.LIMITATIONS.items():
        assert v["en"].strip() and v["ar"].strip(), k


# ------------------------------------------------------------------ static layers
@pytest.mark.data
def test_static_grids_reuse_validated_classes():
    g = data.static_grids()
    counts = [int((g["FHI_class"] == c).sum()) for c in range(1, 6)]
    assert counts == [43425, 84800, 158312, 205640, 69849]     # QGIS §2 / nb 02
    from src.grid import read_raster
    cls_file, _ = read_raster(config.DATA_PROCESSED / "fhi" / "wb_fhi_class.tif")
    valid = np.isfinite(cls_file)
    assert np.array_equal(g["FHI_class"][valid], cls_file[valid].astype(int))


@pytest.mark.data
def test_vector_layers():
    assert len(data.governorates()) == 17
    s = data.schools()
    assert len(s) == 323 and s.crs.to_epsg() == 28191


# ------------------------------------------------------------------ forecast runs
@needs_runs
def test_discovery_finds_only_t11_runs():
    ids = [r.run_id for r in data.discover_runs()]
    assert RUN12 in ids and RUN13 in ids
    assert all("T1405Z" not in i for i in ids)               # the pre-T11 next-24-h run is ignored


@needs_runs
@pytest.mark.parametrize("now, expected", [
    ("2026-12-11T15:00:00", RUN12),                            # 11 Dec: tomorrow = 12 Dec
    ("2026-12-12T13:00:00", RUN13),                            # 12 Dec: tomorrow = 13 Dec
])
def test_tomorrow_request_gets_tomorrows_run(now, expected):
    sel = data.select_forecast(now=utc(now), pointer_path="none.json")
    assert sel["ok"] and sel["run"].run_id == expected and sel["freshness"]["status"] == "tomorrow"
    assert sel["warnings"] == []


@needs_runs
def test_no_archived_run_is_returned_for_tomorrow():
    sel = data.select_forecast(now=utc("2026-12-14T08:00:00"), pointer_path="none.json")
    assert sel["ok"] is False and sel["code"] == "no_forecast"
    assert sel["details"]["latest_available"]["forecast_day"] == "2026-12-13"
    assert "ARCHIVED" in sel["details"]["latest_available"]["label"]


@needs_runs
def test_same_day_forecast_is_not_tomorrow():
    sel = data.select_forecast(now=utc("2026-12-13T08:00:00"), pointer_path="none.json")
    assert sel["ok"] is False                                  # 13 Dec run describes TODAY, not tomorrow


@needs_runs
def test_explicit_archived_request_is_labelled():
    sel = data.select_forecast(forecast_date="2026-12-12", now=utc("2026-12-14T08:00:00"), pointer_path="none.json")
    assert sel["ok"] and sel["run"].run_id == RUN12
    assert sel["freshness"]["status"] == "past" and "forecast_archived" in sel["warnings"]
    miss = data.select_forecast(run_id="no_such_run", pointer_path="none.json")
    assert miss["ok"] is False and miss["code"] == "no_forecast"


@needs_runs
def test_pointer_is_preferred_and_invalid_pointer_is_reported(tmp_path):
    p = tmp_path / "forecast_latest.json"
    p.write_text(json.dumps({"run_id": RUN12, "window_local_date": "2026-12-12",
                             "rain_raster": str(config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif"),
                             "runoff_raster": str(config.RUNOFF_OUT / "wb_Q_ecmwf_ifs_2026121106_for20261212.tif")}))
    sel = data.select_forecast(now=utc("2026-12-11T15:00:00"), pointer_path=p)
    assert sel["ok"] and sel["run"].found_by == "pointer"
    p.write_text(json.dumps({"run_id": RUN12}))                # incomplete pointer
    sel = data.select_forecast(now=utc("2026-12-11T15:00:00"), pointer_path=p)
    assert sel["ok"] and sel["run"].found_by == "discovery" and "forecast_pointer_invalid" in sel["warnings"]
    p.write_text(json.dumps({"run_id": RUN12, "window_local_date": "2026-12-30",   # date contradicts metadata
                             "rain_raster": str(config.RAIN_OUT / "wb_R_ecmwf_ifs_2026121106_for20261212.tif"),
                             "runoff_raster": str(config.RUNOFF_OUT / "wb_Q_ecmwf_ifs_2026121106_for20261212.tif")}))
    run, problem = data.read_pointer(p)
    assert run is None and "differs" in problem


@needs_runs
def test_cache_reloads_when_the_pointer_changes_or_a_file_is_rewritten(tmp_path):
    rain_dir, q_dir = tmp_path / "rain", tmp_path / "runoff"
    rain_dir.mkdir(); q_dir.mkdir()
    for stem in ("ecmwf_ifs_2026121106_for20261212", "ecmwf_ifs_2026121206_for20261213"):
        for ext in (".tif", ".json"):                          # copies only: validated files are never touched
            shutil.copy(config.RAIN_OUT / f"wb_R_{stem}{ext}", rain_dir)
            shutil.copy(config.RUNOFF_OUT / f"wb_Q_{stem}{ext}", q_dir)
    paths = dict(rain_dir=rain_dir, runoff_dir=q_dir, pointer_path=tmp_path / "p.json")
    a = data.select_forecast(now=utc("2026-12-11T15:00:00"), **paths)["run"]
    b = data.select_forecast(now=utc("2026-12-12T13:00:00"), **paths)["run"]
    Ra, _ = data.run_grids(a)
    Rb, _ = data.run_grids(b)
    assert a.run_id != b.run_id and not np.array_equal(Ra, Rb, equal_nan=True)
    assert data.run_grids(a)[0] is Ra                          # cached: same object
    f = rain_dir / "wb_R_ecmwf_ifs_2026121106_for20261212.tif"
    t = os.path.getmtime(f) + 10
    os.utime(f, (t, t))                                        # simulate a rewritten file
    Ra2, _ = data.run_grids(a)
    assert Ra2 is not Ra and np.array_equal(Ra2, Ra, equal_nan=True)   # reloaded
    assert sum(1 for k in data._RUN_CACHE if k[0] == a.run_id) == 1   # old copy dropped


# ------------------------------------------------------------------ rain context (forecast vs scenario)
@pytest.mark.data
def test_scenario_80mm_reproduces_validated_mean():
    ctx, err = data.rain_context("scenario", scenario_mm=80)
    assert err is None and ctx.mode == "scenario" and ctx.simple["is_forecast"] is False
    assert round(float(np.nanmean(ctx.Q)), 3) == 5.343          # QGIS §6
    assert "scenario_hypothetical" in ctx.limitations


@pytest.mark.parametrize("kwargs", [
    dict(rain_mode="scenario", scenario_mm=501),
    dict(rain_mode="scenario", scenario_mm=-1),
    dict(rain_mode="scenario", scenario_mm="abc"),
    dict(rain_mode="scenario"),
    dict(rain_mode="scenario", scenario_mm=50, forecast_date="2026-12-12"),
    dict(rain_mode="forecast", scenario_mm=50),
    dict(rain_mode="nowcast"),
])
def test_invalid_rain_inputs(kwargs):
    ctx, err = data.rain_context(**kwargs)
    assert ctx is None and err[0] == "invalid_input"


@needs_runs
def test_forecast_context_and_missing_forecast():
    ctx, err = data.rain_context(now=utc("2026-12-12T13:00:00"), pointer_path="none.json")
    assert err is None and ctx.simple["forecast_day"] == "2026-12-13" and ctx.simple["is_tomorrow"]
    ctx, err = data.rain_context(now=utc("2026-12-14T08:00:00"), pointer_path="none.json")
    assert ctx is None and err[0] == "no_forecast" and "2026-12-13" in err[1]
