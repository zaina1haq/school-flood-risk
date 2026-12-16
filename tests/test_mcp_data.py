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
def test_no_archived_run_is_returned_for_tomorrow(tmp_path):
    # Step 8.2 (15 Dec): isolated on copies of the 12 / 13 Dec runs, because a real refresh may add newer runs
    rain_dir, q_dir = _copy_runs(tmp_path)
    sel = data.select_forecast(now=utc("2026-12-14T08:00:00"), pointer_path="none.json",
                               rain_dir=rain_dir, runoff_dir=q_dir)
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
    same_files = (str(f.resolve()), str((q_dir / "wb_Q_ecmwf_ifs_2026121106_for20261212.tif").resolve()))
    assert sum(1 for k in data._RUN_CACHE if (k[0][0], k[1][0]) == same_files) == 1   # old copy dropped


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
def test_forecast_context_and_missing_forecast(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path)              # isolated (Step 8.2 may publish newer runs)
    ctx, err = data.rain_context(now=utc("2026-12-12T13:00:00"), pointer_path="none.json",
                                 rain_dir=rain_dir, runoff_dir=q_dir)
    assert err is None and ctx.simple["forecast_day"] == "2026-12-13" and ctx.simple["is_tomorrow"]
    ctx, err = data.rain_context(now=utc("2026-12-14T08:00:00"), pointer_path="none.json",
                                 rain_dir=rain_dir, runoff_dir=q_dir)
    assert ctx is None and err[0] == "no_forecast" and "2026-12-13" in err[1]


# ------------------------------------------------------------------ review fixes of 15 Dec (F01, F02, F10.1-F10.5)
STEM12, STEM13 = "ecmwf_ifs_2026121106_for20261212", "ecmwf_ifs_2026121206_for20261213"


def _copy_runs(tmp_path, stems=(STEM12, STEM13)):
    """Copies of the two validated runs (the originals are never touched)."""
    rain_dir, q_dir = tmp_path / "rain", tmp_path / "runoff"
    rain_dir.mkdir(exist_ok=True)
    q_dir.mkdir(exist_ok=True)
    for stem in stems:
        for ext in (".tif", ".json"):
            shutil.copy(config.RAIN_OUT / f"wb_R_{stem}{ext}", rain_dir)
            shutil.copy(config.RUNOFF_OUT / f"wb_Q_{stem}{ext}", q_dir)
    return rain_dir, q_dir


def _pointer(path, run_id, day, rain, q):
    path.write_text(json.dumps({"run_id": run_id, "window_local_date": day,
                                "rain_raster": str(rain), "runoff_raster": str(q)}))
    return path


@needs_runs
def test_f01_pointer_with_rain_of_one_day_and_runoff_of_another_is_refused(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path)
    p = _pointer(tmp_path / "p.json", RUN12, "2026-12-12",
                 rain_dir / f"wb_R_{STEM12}.tif", q_dir / f"wb_Q_{STEM13}.tif")      # R 12 Dec + Q 13 Dec
    run, problem = data.read_pointer(p)
    assert run is None and "inconsistent" in problem and "made from" in problem
    sel = data.select_forecast(now=utc("2026-12-11T15:00:00"), rain_dir=rain_dir, runoff_dir=q_dir, pointer_path=p)
    assert sel["ok"] and sel["run"].found_by == "discovery" and "forecast_pointer_invalid" in sel["warnings"]
    assert sel["run"].runoff_path.endswith(f"wb_Q_{STEM12}.tif")                     # the consistent pair


@needs_runs
def test_f01_discovery_skips_a_run_whose_runoff_belongs_to_another_day(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path)
    for ext in (".tif", ".json"):                                                   # Q of 13 Dec under the 12 Dec name
        shutil.copy(config.RUNOFF_OUT / f"wb_Q_{STEM13}{ext}", q_dir / f"wb_Q_{STEM12}{ext}")
    problems = []
    ids = [r.run_id for r in data.discover_runs(rain_dir, q_dir, problems)]
    assert ids == [RUN13] and any(STEM12 in p and "made from" in p for p in problems)
    sel = data.select_forecast(now=utc("2026-12-11T15:00:00"), rain_dir=rain_dir, runoff_dir=q_dir,
                               pointer_path=tmp_path / "none.json")
    assert sel["ok"] is False and sel["code"] == "no_forecast"                       # never served mixed
    assert sel["details"]["skipped_runs"]


@needs_runs
def test_f01_runoff_metadata_that_disagrees_with_the_rain_is_refused(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path, (STEM12,))
    qj = q_dir / f"wb_Q_{STEM12}.json"
    meta = json.loads(qj.read_text(encoding="utf-8"))
    meta["init_utc"] = "2026-12-10T06:00Z"                                         # another model run
    qj.write_text(json.dumps(meta), encoding="utf-8")
    problems = []
    assert data.discover_runs(rain_dir, q_dir, problems) == [] and "init_utc" in problems[0]


@needs_runs
def test_f10_2_pointer_without_rain_metadata_is_not_reconstructed(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path, (STEM12,))
    (rain_dir / f"wb_R_{STEM12}.json").unlink()
    p = _pointer(tmp_path / "p.json", RUN12, "2026-12-12", rain_dir / f"wb_R_{STEM12}.tif", q_dir / f"wb_Q_{STEM12}.tif")
    run, problem = data.read_pointer(p)
    assert run is None and "metadata file missing" in problem


@needs_runs
def test_f10_2_pointer_run_id_must_match_the_metadata(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path, (STEM12,))
    p = _pointer(tmp_path / "p.json", "made_up_run", "2026-12-12", rain_dir / f"wb_R_{STEM12}.tif", q_dir / f"wb_Q_{STEM12}.tif")
    run, problem = data.read_pointer(p)
    assert run is None and "run_id" in problem


@needs_runs
def test_f10_1_corrupt_metadata_does_not_hide_the_other_runs(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path)
    (rain_dir / f"wb_R_{STEM12}.json").write_text("{ not json", encoding="utf-8")
    problems = []
    assert [r.run_id for r in data.discover_runs(rain_dir, q_dir, problems)] == [RUN13]
    assert "unreadable" in problems[0]
    sel = data.select_forecast(now=utc("2026-12-12T13:00:00"), rain_dir=rain_dir, runoff_dir=q_dir,
                               pointer_path=tmp_path / "none.json")
    assert sel["ok"] and sel["run"].run_id == RUN13 and "forecast_runs_skipped" in sel["warnings"]


@needs_runs
def test_f10_3_latest_available_is_the_newest_run_even_with_an_older_pointer(tmp_path):
    rain_dir, q_dir = _copy_runs(tmp_path)
    p = _pointer(tmp_path / "p.json", RUN12, "2026-12-12", rain_dir / f"wb_R_{STEM12}.tif", q_dir / f"wb_Q_{STEM12}.tif")
    sel = data.select_forecast(now=utc("2026-12-14T08:00:00"), rain_dir=rain_dir, runoff_dir=q_dir, pointer_path=p)
    assert sel["ok"] is False and sel["details"]["latest_available"]["forecast_day"] == "2026-12-13"


@needs_runs
def test_f10_5_same_run_id_in_two_folders_gets_two_cache_entries(tmp_path):
    d1, d2 = tmp_path / "a", tmp_path / "b"
    d1.mkdir(); d2.mkdir()
    r1, q1 = _copy_runs(d1, (STEM12,))
    r2, q2 = _copy_runs(d2, (STEM12,))
    a = data.discover_runs(r1, q1)[0]
    b = data.discover_runs(r2, q2)[0]
    assert a.run_id == b.run_id and a.file_key() != b.file_key()
    Ra, _ = data.run_grids(a)
    Rb, _ = data.run_grids(b)
    assert Ra is not Rb and len(data._RUN_CACHE) == 2


@needs_runs
@pytest.mark.parametrize("kwargs, code", [
    (dict(forecast_date="2026-12-12", run_id=RUN13), "invalid_input"),     # F02: run of 13 Dec, date 12 Dec
    (dict(forecast_date="12/12/2026"), "invalid_input"),
    (dict(forecast_date="tomorrow"), "invalid_input"),
    (dict(forecast_date="2026-02-30"), "invalid_input"),
    (dict(run_id=""), "invalid_input"),
])
def test_f02_contradictory_or_malformed_forecast_requests(kwargs, code):
    sel = data.select_forecast(now=utc("2026-12-14T08:00:00"), pointer_path="none.json", **kwargs)
    assert sel["ok"] is False and sel["code"] == code
    ctx, err = data.rain_context(now=utc("2026-12-14T08:00:00"), pointer_path="none.json", **kwargs)
    assert ctx is None and err[0] == "invalid_input"


@needs_runs
def test_f02_compatible_date_and_run_id_are_accepted():
    sel = data.select_forecast(forecast_date="2026-12-13", run_id=RUN13, now=utc("2026-12-14T08:00:00"),
                               pointer_path="none.json")
    assert sel["ok"] and sel["run"].run_id == RUN13 and "forecast_archived" in sel["warnings"]


@needs_runs
def test_unknown_run_id_message_names_the_run_id_not_the_date():
    # Stage 5 (15 Dec): a file stem is not a run id; the message must not say "no forecast for <date>"
    # when the date exists and only the run id is unknown.
    ctx, err = data.rain_context(forecast_date="2026-12-13", run_id="ecmwf_ifs_2026121106_for20261212",
                                 now=utc("2026-12-14T08:00:00"), pointer_path="none.json")
    assert ctx is None and err[0] == "no_forecast"
    assert "run_id 'ecmwf_ifs_2026121106_for20261212'" in err[1] and "available for 2026-12-13" not in err[1]
    assert err[3]["requested_run_id"] == "ecmwf_ifs_2026121106_for20261212"
