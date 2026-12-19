"""Pre-agent stabilization (15 Dec): regression tests for audit findings AUD2-F03 (freshness),
AUD2-F04 (transactional publication and recovery), AUD2-F05 (mandatory provenance), AUD2-F06
(forecast pointer contract) and AUD2-F12 (no NaN warnings). Isolated fixtures only (tmp folders,
fake Open-Meteo); no live forecast file is touched."""
import hashlib
import json
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest

from src import config, refresh as rf
from src.forecast_bundle import (BundleError, check_provenance, load_pointer, manifest_path, validate_bundle,
                                 validate_published)
from src.grid import master_profile
from mcp_server import data
from test_rain import FakeOpenMeteo
from test_refresh import NOW, TOMORROW, Offline, PartialOpenMeteo, dirs, run, small_S  # noqa: F401 (fixtures)

STEM_A = "wb_R_ecmwf_ifs_2026121106_for20261212"
STEM_B = "wb_R_ecmwf_ifs_2026121112_for20261212"
LATER = datetime(2026, 12, 11, 19, 5, tzinfo=timezone.utc)        # run 12 UTC available since 18:00
NEWER = {"init": 1796968800 + 21600, "available": 1796968800 + 43200}


class Crash(BaseException):
    """Simulates the process dying (power off): not caught by `except Exception`, so no rollback runs."""


def fake_screening(r_tif, q_tif, S, csv_dir, gpkg_dir, report):
    """Stands in for the real school screening (needs the real grid): writes the two output files."""
    name = Path(q_tif).stem[len("wb_Q_"):]
    files = [Path(csv_dir) / f"school_screening_nablus_{name}.csv", Path(gpkg_dir) / f"school_screening_nablus_{name}.gpkg"]
    for f in files:
        f.write_text(f"screening of {name}", encoding="utf-8")
    report["screening"] = {"schools": 0}
    return files


def snapshot(d) -> dict:
    """Every published file / folder with its content hash (folders: names of their files)."""
    out = {}
    for key in ("rain", "runoff", "results", "processed", "archive"):
        for p in sorted(Path(d[key]).rglob("*")):
            if p.name.startswith(".") or p.name in (config.FORECAST_STATUS_NAME, "forecast_latest.json"):
                continue
            out[p.relative_to(d[key].parent).as_posix()] = (hashlib.sha256(p.read_bytes()).hexdigest()
                                                           if p.is_file() else "dir")
    return out


def select(d, now=LATER):
    return data.select_forecast(now=now, rain_dir=d["rain"], runoff_dir=d["runoff"], pointer_path=d["pointer"])


@pytest.fixture
def with_a(dirs, small_S, monkeypatch):
    """Run A (06 UTC) for 12 Dec is published, with (fake) school screening."""
    monkeypatch.setattr(rf, "_screening", fake_screening)
    a = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert a["status"] == "published", a
    return a


def b_targets(d) -> dict:
    t = rf.bundle_files(STEM_B, d["rain"], d["runoff"], d["results"], d["processed"])
    return {**t, "archive_run": d["archive"]}


STEPS = ["rain_pointid_metadata", "rain_pointid_raster", "rain_points", "runoff_raster", "runoff_metadata",
         "rain_raster", "rain_metadata", "screening_csv", "screening_gpkg", "archive_run", "completion"]


def inject(monkeypatch, d, step, exc):
    """Make publication step `step` of run B raise `exc`."""
    if step == "completion":
        def broken_completion(*a, **k):
            raise exc("injected failure at the commit point")
        monkeypatch.setattr(rf, "write_completion", broken_completion)
        return
    target = b_targets(d)[step]
    real = rf._move

    def move(src, dst):
        if (step == "archive_run" and Path(dst).parent == Path(target)) or Path(dst) == Path(target):
            raise exc(f"injected failure while publishing {step}")
        real(src, dst)
    monkeypatch.setattr(rf, "_move", move)


# ============================================================ AUD2-F04: failure injection, every phase
@pytest.mark.parametrize("step", STEPS)
def test_failure_at_any_publication_step_rolls_back_and_keeps_the_last_valid_forecast(dirs, small_S, with_a,
                                                                                         monkeypatch, step):
    before, pointer_before = snapshot(dirs), dirs["pointer"].read_text()
    inject(monkeypatch, dirs, step, OSError)
    rep = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert rep["status"] == "failed" and "moved back to staging" in rep["reason"], rep
    assert snapshot(dirs) == before and dirs["pointer"].read_text() == pointer_before
    assert not manifest_path(dirs["rain"] / f"{STEM_B}.tif").exists()
    sel = select(dirs)
    assert sel["ok"] and sel["run"].run_id == with_a["run_id"] and sel["freshness"]["status"] == "tomorrow"
    st = json.loads((dirs["processed"] / config.FORECAST_STATUS_NAME).read_text())
    assert st["last_attempt_status"] == "failed" and st["last_success_run_id"] == with_a["run_id"]


@pytest.mark.parametrize("step", STEPS)
def test_crash_at_any_publication_step_is_invisible_and_recovered_by_the_next_refresh(dirs, small_S, with_a,
                                                                                       monkeypatch, step):
    a_files = snapshot(dirs)
    pointer_before = dirs["pointer"].read_text()
    inject(monkeypatch, dirs, step, Crash)
    with pytest.raises(Crash):
        run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert not (dirs["archive"] / ".refresh.lock").exists()
    # readers never see the unfinished run B: A stays tomorrow's forecast, the pointer is unchanged
    problems = []
    runs = data.discover_runs(dirs["rain"], dirs["runoff"], problems)
    assert [r.run_id for r in runs] == [with_a["run_id"]]
    if step in ("screening_csv", "screening_gpkg", "archive_run", "completion"):     # R metadata already moved
        assert any("incomplete bundle" in p for p in problems)          # R metadata visible, manifest missing
    sel = select(dirs)
    assert sel["ok"] and sel["run"].run_id == with_a["run_id"] and dirs["pointer"].read_text() == pointer_before
    # the next refresh quarantines the leftovers (never deletes) and publishes B completely
    monkeypatch.setattr(rf, "_move", _plain_move)
    monkeypatch.setattr(rf, "write_completion", _real_write_completion)
    rep = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert rep["status"] == "published", rep
    if step != STEPS[0]:
        assert rep["recovered"] and rep["recovered"][0]["stem"] == STEM_B and rep["recovered"][0]["quarantined"]
        qdir = dirs["archive"].parent / "_refresh_staging" / "_quarantine"
        assert any(qdir.rglob(f"{STEM_B}_pointid.json"))
    after = snapshot(dirs)
    assert all(after[k] == v for k, v in a_files.items())                # run A untouched
    b = validate_published(dirs["rain"] / f"{STEM_B}.tif", dirs["runoff"] / f"wb_Q_{STEM_B[5:]}.tif")
    assert set(rf.SCREENING_ROLES) <= set(b["completion"]["files"])
    assert select(dirs)["run"].run_id == rep["run_id"]


_real_write_completion = rf.write_completion


def _plain_move(src, dst):
    if Path(dst).exists():
        raise rf.RefreshError("exists")
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    rf.os.replace(src, dst)


def test_crash_after_the_commit_point_leaves_a_complete_bundle_and_the_next_run_fixes_the_pointer(
        dirs, small_S, with_a, monkeypatch):
    def dead(*a, **k):
        raise Crash()
    monkeypatch.setattr(rf, "write_pointer", dead)
    with pytest.raises(Crash):
        run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    b_ids = [r.run_id for r in data.discover_runs(dirs["rain"], dirs["runoff"])]
    assert len(b_ids) == 2                                                 # B is complete (manifest written)
    sel = select(dirs)
    assert sel["run"].run_id == with_a["run_id"] and "forecast_newer_local_run_exists" in sel["warnings"]
    monkeypatch.undo()
    monkeypatch.setattr(rf, "_screening", fake_screening)
    rep = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert rep["status"] == "up_to_date" and json.loads(dirs["pointer"].read_text())["run_id"] == rep["run_id"]


def test_pointer_write_failure_is_reported_and_the_bundle_stays_published(dirs, small_S, with_a, monkeypatch):
    def broken(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(rf, "write_pointer", broken)
    rep = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert rep["status"] == "published" and any("pointer_not_updated" in w for w in rep["warnings"])
    assert json.loads(dirs["pointer"].read_text())["run_id"] == with_a["run_id"]


def test_up_to_date_requires_the_school_screening_outputs(dirs, small_S, monkeypatch):
    first = run(dirs, small_S, FakeOpenMeteo(), screening=False)          # published WITHOUT screening
    assert first["status"] == "published"

    def failing(*a, **k):
        raise RuntimeError("school layer unreadable")
    monkeypatch.setattr(rf, "_screening", failing)
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "failed" and "not reported as up to date" in rep["reason"]
    monkeypatch.setattr(rf, "_screening", fake_screening)
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "up_to_date" and "screening_outputs_restored" in rep["warnings"]
    b = validate_published(dirs["rain"] / f"{STEM_A}.tif", dirs["runoff"] / f"wb_Q_{STEM_A[5:]}.tif")
    assert b["completion"]["screening"] is True and set(rf.SCREENING_ROLES) <= set(b["completion"]["files"])
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "up_to_date" and "screening_outputs_restored" not in rep["warnings"]


def test_a_published_file_changed_afterwards_makes_the_bundle_invalid_but_is_never_moved(dirs, small_S, with_a):
    q_json = dirs["runoff"] / f"wb_Q_{STEM_A[5:]}.json"
    meta = json.loads(q_json.read_text())
    q_json.write_text(json.dumps(meta | {"note": "edited"}), encoding="utf-8")
    problems = []
    assert data.discover_runs(dirs["rain"], dirs["runoff"], problems) == []
    assert "changed since publication" in problems[0]
    moved = rf.recover_partial(dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"], dirs["archive"],
                               dirs["archive"].parent / "q")
    assert moved == [] and q_json.exists()                                 # published bundles are never moved


def test_recovery_never_touches_legacy_files(dirs):
    legacy = dirs["rain"] / "wb_R_ecmwf_ifs_2026121206_for20261213.json"
    legacy.write_text(json.dumps({"run_id": "x", "window_local_date": "2026-12-13"}), encoding="utf-8")
    assert rf.recover_partial(dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"], dirs["archive"],
                              dirs["archive"].parent / "q") == []
    assert legacy.exists()


def test_status_file_records_attempts_success_and_provider_checks(dirs, small_S, with_a):
    path = dirs["processed"] / config.FORECAST_STATUS_NAME
    st = json.loads(path.read_text())
    assert st["last_success_run_id"] == with_a["run_id"] and st["last_attempt_status"] == "published"
    assert st["provider_latest_run_utc"] == "2026-12-11T06:00Z" and st["provider_checked_utc"] == "2026-12-11T13:05Z"
    rep = run(dirs, small_S, Offline(), now=LATER)
    assert rep["status"] == "kept_existing"
    st = json.loads(path.read_text())
    assert st["last_attempt_status"] == "kept_existing" and st["last_attempt_utc"] == "2026-12-11T19:05Z"
    assert st["last_success_utc"] == "2026-12-11T13:05Z" and st["provider_last_error_utc"] == "2026-12-11T19:05Z"


# ============================================================ AUD2-F03: freshness facts
def test_freshness_distinguishes_tomorrow_local_newest_and_provider(dirs, small_S, with_a):
    ctx, err = data.rain_context(now=LATER, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"],
                                 pointer_path=dirs["pointer"])
    assert err is None
    f = ctx.technical["forecast_freshness"]
    assert f["targets_tomorrow"] is True and f["forecast_day"] == TOMORROW
    assert f["model_run_utc"] == "2026-12-11T06:00Z" and f["model_age_hours"] == 13.1
    assert f["published_utc_source"] == "completion_manifest" and f["published_utc"]
    assert f["provenance_schema"] == 2 and f["is_newest_local_run"] is True
    assert f["provider"]["status"] == "latest_run_at_last_check" and f["provider"]["newer_run_on_provider"] is False
    assert f["last_successful_refresh"] == "2026-12-11T13:05Z" and f["refresh_status"] == "published"
    assert ctx.simple["model_run_utc"] == "2026-12-11T06:00Z" and ctx.simple["provider_check"] == f["provider"]["status"]
    # the provider has announced a newer run (12 UTC) since: said explicitly, the run is still tomorrow's
    path = dirs["processed"] / config.FORECAST_STATUS_NAME
    st = json.loads(path.read_text())
    path.write_text(json.dumps(st | {"provider_latest_run_utc": "2026-12-11T12:00Z",
                                     "provider_checked_utc": "2026-12-11T18:30Z"}), encoding="utf-8")
    ctx, _ = data.rain_context(now=LATER, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    f = ctx.technical["forecast_freshness"]
    assert f["provider"]["newer_run_on_provider"] is True and "forecast_newer_model_run_exists" in ctx.warnings
    assert ctx.simple["freshness_status"] == "tomorrow"


def test_without_a_refresh_status_the_provider_check_is_unverified_and_said_so(dirs, small_S, with_a):
    (dirs["processed"] / config.FORECAST_STATUS_NAME).unlink()
    ctx, _ = data.rain_context(now=LATER, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    f = ctx.technical["forecast_freshness"]
    assert f["provider"]["status"] == "unverified" and f["provider"]["newer_run_on_provider"] is None
    assert "could not be verified" in f["provider"]["note"] and "provider_run_unverified" in ctx.limitations
    assert f["last_refresh_attempt"] is None and f["last_successful_refresh"] is None


def test_archived_run_keeps_its_facts_and_is_never_tomorrow(dirs, small_S, with_a):
    later_day = datetime(2026, 12, 13, 9, tzinfo=timezone.utc)
    ctx, err = data.rain_context(forecast_date=TOMORROW, now=later_day, rain_dir=dirs["rain"],
                                 runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    f = ctx.technical["forecast_freshness"]
    assert f["targets_tomorrow"] is False and f["freshness_status"] == "past" and "archived_forecast" in ctx.limitations
    assert f["model_age_hours"] == 51.0
    _, err = data.rain_context(now=later_day, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    assert err[0] == "no_forecast"


# ============================================================ AUD2-F06: pointer contract
BAD_POINTERS = {
    "invalid JSON": "{broken",
    "empty file": "",
    "list": "[]",
    "null": "null",
    "number": "42",
    "missing fields": json.dumps({"run_id": "x"}),
    "non-text field": json.dumps({"run_id": 5, "window_local_date": TOMORROW, "rain_raster": "a", "runoff_raster": "b"}),
    "bad date": json.dumps({"run_id": "x", "window_local_date": "2026-13-01", "rain_raster": "rain/wb_R_a.tif",
                            "runoff_raster": "runoff/wb_Q_a.tif"}),
    "wrong raster names": json.dumps({"run_id": "x", "window_local_date": TOMORROW, "rain_raster": "rain/other.tif",
                                      "runoff_raster": "runoff/wb_Q_a.tif"}),
    "missing files": json.dumps({"run_id": "x", "window_local_date": TOMORROW, "rain_raster": "rain/wb_R_none.tif",
                                 "runoff_raster": "runoff/wb_Q_none.tif"}),
    "NUL in path": json.dumps({"run_id": "x", "window_local_date": TOMORROW, "rain_raster": "rain/wb_R_\u0000.tif",
                               "runoff_raster": "runoff/wb_Q_a.tif"}),
}


@pytest.mark.parametrize("case", sorted(BAD_POINTERS))
def test_invalid_pointer_is_reported_never_raised(dirs, small_S, with_a, case):
    dirs["pointer"].write_text(BAD_POINTERS[case], encoding="utf-8")
    body, paths, problem = load_pointer(dirs["pointer"])
    assert body is None and paths is None and problem
    run_, problem2 = data.read_pointer(dirs["pointer"])
    assert run_ is None and problem2
    sel = select(dirs)                                                   # falls back to validated discovery
    assert sel["ok"] and sel["run"].found_by == "discovery" and "forecast_pointer_invalid" in sel["warnings"]
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)            # the refresh repairs it (was AttributeError)
    assert rep["status"] == "up_to_date" and any("invalid pointer replaced" in w for w in rep["warnings"])
    assert data.read_pointer(dirs["pointer"])[1] is None


def test_missing_pointer_is_not_a_problem(tmp_path):
    assert load_pointer(tmp_path / "none.json") == (None, None, None)
    assert data.read_pointer(tmp_path / "none.json") == (None, None)


def test_pointer_to_an_incomplete_bundle_is_refused(dirs, small_S, with_a, monkeypatch):
    inject(monkeypatch, dirs, "archive_run", Crash)
    with pytest.raises(Crash):
        run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    rf.write_pointer(dirs["pointer"], {"run_id": "ecmwf_ifs_2026121112_req20261211T1905Z",
                                       "window_local_date": TOMORROW,
                                       "rain_raster": dirs["rain"] / f"{STEM_B}.tif",
                                       "runoff_raster": dirs["runoff"] / f"wb_Q_{STEM_B[5:]}.tif"})
    run_, problem = data.read_pointer(dirs["pointer"])
    assert run_ is None and "incomplete bundle" in problem


# ============================================================ AUD2-F05: mandatory provenance
PROV = {"run_id": "ecmwf_ifs_2026121506_req20261215T1000Z", "model": "ecmwf_ifs", "init_utc": "2026-12-15T06:00Z",
        "window_local_date": "2026-12-16", "window_start_utc": "2026-12-15T22:00Z",
        "window_end_utc": "2026-12-16T22:00Z", "window_hours": 24, "timezone": "Asia/Hebron"}
R2 = PROV | {"bundle_schema": 2, "archive_run": PROV["run_id"]}
Q2 = PROV | {"bundle_schema": 2, "R_source": "wb_R_x.tif"}
LEGACY = PROV | {"init_utc": "2026-12-14T06:00Z"}


def check(r, q):
    return check_provenance(r, q, "wb_R_x.tif", "wb_Q_x.tif")


def test_complete_schema_2_and_legacy_provenance_pass():
    assert check(R2, Q2) == 2
    assert check(LEGACY, {k: v for k, v in LEGACY.items() if k not in ("run_id", "timezone")}
                 | {"R_source": "wb_R_x.tif"}) == "legacy-1"


@pytest.mark.parametrize("drop", ["run_id", "init_utc", "model", "window_local_date", "window_start_utc",
                                  "window_end_utc", "window_hours", "timezone", "R_source"])
def test_schema_2_runoff_metadata_missing_any_field_is_refused(drop):
    """The audit's case: run_id and init_utc removed from Q were accepted. Now every field is mandatory."""
    with pytest.raises(BundleError, match=drop):
        check(R2, {k: v for k, v in Q2.items() if k != drop})


@pytest.mark.parametrize("drop", ["run_id", "init_utc", "timezone", "archive_run"])
def test_schema_2_rain_metadata_missing_any_field_is_refused(drop):
    with pytest.raises(BundleError, match=drop):
        check({k: v for k, v in R2.items() if k != drop}, Q2)


def test_the_audit_case_on_a_real_style_legacy_bundle_is_refused():
    q = {k: v for k, v in LEGACY.items() if k not in ("run_id", "init_utc", "timezone")} | {"R_source": "wb_R_x.tif"}
    with pytest.raises(BundleError, match="init_utc"):
        check(LEGACY, q)


def test_a_new_run_cannot_escape_the_strict_rules_by_omitting_bundle_schema():
    with pytest.raises(BundleError, match="must be written with bundle_schema 2"):
        check(PROV, PROV | {"R_source": "wb_R_x.tif"})


@pytest.mark.parametrize("field, value", [
    ("window_hours", "24"), ("window_hours", 26), ("window_hours", True), ("init_utc", "yesterday"),
    ("init_utc", "2026-12-15T06:00"), ("window_local_date", "2026-13-01"), ("timezone", "Mars/Olympus"),
    ("run_id", ""), ("model", None)])
def test_malformed_fields_are_refused(field, value):
    with pytest.raises(BundleError, match=field):
        check(R2 | {field: value}, Q2 | {field: value})


@pytest.mark.parametrize("change, message", [
    ({"window_end_utc": "2026-12-16T23:00Z"}, "next local midnight"),       # AUD3-F01: end checked exactly
    ({"window_hours": 23}, "is not the length of local day"),
    ({"window_start_utc": "2026-12-15T23:00Z", "window_end_utc": "2026-12-16T23:00Z"}, "local midnight"),
    ({"init_utc": "2026-12-16T00:00Z"}, "later than the window start"),
])
def test_inconsistent_windows_are_refused(change, message):
    with pytest.raises(BundleError, match=message):
        check(R2 | change, Q2 | change)


@pytest.mark.parametrize("r, q, message", [
    (R2, {k: v for k, v in Q2.items() if k != "bundle_schema"}, "bundle_schema"),
    (R2 | {"bundle_schema": 3}, Q2 | {"bundle_schema": 3}, "bundle_schema"),
    (R2, Q2 | {"run_id": "another"}, "disagree on run_id"),
    (R2, Q2 | {"window_local_date": "2026-12-17"}, "disagree on window_local_date"),
    (R2 | {"model": "icon_eu"}, Q2 | {"model": "icon_eu"}, "forecast source"),
])
def test_contradictory_metadata_is_refused(r, q, message):
    with pytest.raises(BundleError, match=message):
        check(r, q)


def test_scenarios_are_unchanged(tmp_path):
    from test_forecast_bundle import _write
    r = _write(tmp_path / "TEST_wb_R_uniform80.tif")
    q = _write(tmp_path / "TEST_wb_Q_uniform80.tif")
    assert validate_bundle(r, q)["kind"] == "scenario"


@pytest.mark.skipif(not config.RAIN_OUT.exists(), reason="forecast runs not on this machine")
def test_the_live_and_archived_project_bundles_still_pass_as_legacy():
    from src.forecast_bundle import LEGACY_CUTOFF_UTC, parse_utc
    problems = []
    runs = data.discover_runs(problems=problems)
    assert {r.window_local_date for r in runs} >= {"2026-12-12", "2026-12-13"} and problems == []
    for r in runs:                       # runs before the cutoff are legacy; refreshed runs after it are schema 2
        assert r.schema == ("legacy-1" if parse_utc(r.init_utc) < parse_utc(LEGACY_CUTOFF_UTC) else 2)


# ============================================================ AUD2-F12: no NaN warnings
def test_partial_download_raises_no_runtime_warning_and_is_still_refused(dirs, small_S):
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        rep = run(dirs, small_S, PartialOpenMeteo())
    assert rep["status"] == "failed" and "miss hours" in rep["reason"]
    assert rep["staging"]


def test_build_rain_statistics_ignore_cells_without_rain(tmp_path):
    from src.rain import build_rain, fetch_run, request_lattice
    from src.rain import local_day_window  # noqa: F401
    S = np.full((config.GRID_HEIGHT, config.GRID_WIDTH), np.nan)
    S[600:610, 300:310] = 200.0
    run_dir = fetch_run(request_lattice(S), day=datetime(2026, 12, 12).date(), archive=tmp_path / "a",
                        session=PartialOpenMeteo(), sleep=lambda s: None, now=NOW)
    with warnings.catch_warnings():
        warnings.simplefilter("error", RuntimeWarning)
        built = build_rain(run_dir, S, out_dir=tmp_path / "r")
    assert built["points_with_missing_hours"] > 0
    assert built["R_min_mm"] is None and built["R_mean_mm"] is None and built["R_max_mm"] is None
    assert master_profile()["width"] == config.GRID_WIDTH


# ============================================================ AUD2-F02 / F03: scheduler-facing behaviour
def test_cli_quiet_mode_and_a_crash_is_logged_not_silent(monkeypatch, capsys, tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("refresh_cli2", config.ROOT / "scripts" / "refresh_forecast.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    log = tmp_path / "log.jsonl"
    monkeypatch.setattr(cli, "REPORT_LOG", log)
    monkeypatch.setattr(cli, "update_database_list", lambda: {"status": "unchanged"})        # no real database in this test
    monkeypatch.setattr(cli, "refresh", lambda screening: {"status": "up_to_date", "reason": "same run"})
    assert cli.main(["--quiet"]) == 0 and capsys.readouterr().out.strip() == "up_to_date: same run"

    def crash(screening):
        raise MemoryError("environment broken")
    monkeypatch.setattr(cli, "refresh", crash)
    assert cli.main(["--quiet"]) == 1
    entry = json.loads(log.read_text().splitlines()[-1])
    assert entry["status"] == "failed" and "MemoryError" in entry["reason"]


def test_scheduling_script_registers_nothing_by_default():
    text = (config.ROOT / "scripts" / "scheduling" / "install_refresh_task.ps1").read_text(encoding="utf-8")
    assert "if (-not $Install)" in text and text.index("if (-not $Install)") < text.index("Register-ScheduledTask -Xml")
    for setting in ("<MultipleInstancesPolicy>IgnoreNew", "<StartWhenAvailable>true", "<WakeToRun>false",
                    "<RunLevel>LeastPrivilege", ".venv\\Scripts\\pythonw.exe", "<WorkingDirectory>"):
        assert setting in text
    assert "zaina" not in text.lower()


def test_describe_layer_reports_the_refresh_status(monkeypatch, tmp_path):
    from mcp_server.tools import library_tools as L
    status = tmp_path / config.FORECAST_STATUS_NAME
    status.write_text(json.dumps({"last_attempt_utc": "2026-12-15T10:20Z", "last_attempt_status": "up_to_date",
                                  "last_success_utc": "2026-12-15T10:20Z"}), encoding="utf-8")
    monkeypatch.setattr(config, "FORECAST_POINTER", tmp_path / "forecast_latest.json")
    r = L.describe_layer("rain_forecast")
    assert r["ok"] and r["simple"]["refresh_status"]["last_attempt_status"] == "up_to_date"
    status.unlink()
    r = L.describe_layer("rain_forecast")
    assert r["simple"]["refresh_status"]["available"] is False
