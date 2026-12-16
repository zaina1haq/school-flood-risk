"""Independent-audit follow-up (15 Dec): regression tests for AUD3-F01 (exact local forecast day),
AUD3-F02 (completion-manifest contract), AUD3-F03 (recovery of damaged published bundles), the
`no_forecast` details used by the H9 mapping (AUD3-F04) and the archived-run provider warning.

Isolated fixtures only (tmp folders, fake Open-Meteo, fake school screening); no live forecast file is
read for writing, damaged or regenerated."""
import hashlib
import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src import config, refresh as rf
from src.forecast_bundle import (REQUIRED_ROLES, SCREENING_ROLES, BundleError, check_provenance, manifest_path,
                                 validate_published, write_completion)
from src.rain import local_day_window
from mcp_server import data
from test_rain import FakeOpenMeteo
from test_refresh import NOW, TOMORROW, dirs, run, small_S  # noqa: F401 (fixtures)
from test_pre_agent_stabilization import Crash, STEM_A, fake_screening, with_a  # noqa: F401 (fixtures)

Q_STEM_A = "wb_Q_" + STEM_A[len("wb_R_"):]
NEXT_HOUR = NOW + timedelta(hours=1)          # same model run, a new download gets a new run_id


def fmt(t):
    return t.strftime("%Y-%m-%dT%H:%MZ")


# ============================================================ AUD3-F01: exact local forecast day
def meta(day: str, start, end, hours):
    base = {"run_id": "ecmwf_ifs_x", "model": "ecmwf_ifs", "init_utc": fmt(start - timedelta(hours=18)),
            "window_local_date": day, "window_start_utc": fmt(start), "window_end_utc": fmt(end),
            "window_hours": hours, "timezone": "Asia/Hebron", "bundle_schema": 2}
    return base | {"archive_run": "ecmwf_ifs_x"}, base | {"R_source": "wb_R_x.tif"}


def check(day, start, end, hours):
    r, q = meta(day, start, end, hours)
    return check_provenance(r, q, "wb_R_x.tif", "wb_Q_x.tif")


def transition_days(year=2026):
    """The real 23 h and 25 h local days of `year` in Asia/Hebron (from the tz database, not hard-coded)."""
    out = {}
    d = date(year, 1, 1)
    while d.year == year:
        s, e = local_day_window(d)
        h = (e - s) / timedelta(hours=1)
        if h != 24:
            out[int(h)] = d
        d += timedelta(days=1)
    return out


def test_transition_days_exist_and_local_day_window_takes_the_declared_zone():
    t = transition_days()
    assert set(t) == {23, 25}
    s, e = local_day_window(date(2026, 12, 16), ZoneInfo("UTC"))
    assert (s, e) == (datetime(2026, 12, 16, tzinfo=timezone.utc), datetime(2026, 12, 17, tzinfo=timezone.utc))


def test_ordinary_and_genuine_daylight_saving_days_pass():
    for d in [date(2026, 12, 16), *transition_days().values()]:
        s, e = local_day_window(d)
        assert check(d.isoformat(), s, e, int((e - s) / timedelta(hours=1))) == 2


def test_the_audit_case_23_h_ending_at_21_utc_is_refused():
    s, _ = local_day_window(date(2026, 12, 16))
    with pytest.raises(BundleError, match="next local midnight"):
        check("2026-12-16", s, s + timedelta(hours=23), 23)


@pytest.mark.parametrize("hours", [23, 25])
def test_wrong_23_and_25_hour_windows_on_an_ordinary_day_are_refused(hours):
    s, _ = local_day_window(date(2026, 12, 16))
    with pytest.raises(BundleError, match="next local midnight"):
        check("2026-12-16", s, s + timedelta(hours=hours), hours)


@pytest.mark.parametrize("length", [23, 25])
def test_a_24_hour_window_claimed_on_a_transition_day_is_refused(length):
    d = transition_days()[length]
    s, _ = local_day_window(d)
    with pytest.raises(BundleError, match="next local midnight"):
        check(d.isoformat(), s, s + timedelta(hours=24), 24)


def test_incorrect_end_timestamp_or_hours_are_refused():
    s, e = local_day_window(date(2026, 12, 16))
    with pytest.raises(BundleError, match="next local midnight"):
        check("2026-12-16", s, e + timedelta(minutes=30), 24)
    with pytest.raises(BundleError, match="is not the length of local day"):
        check("2026-12-16", s, e, 25)
    with pytest.raises(BundleError, match="start at local midnight"):
        check("2026-12-16", s + timedelta(hours=1), e + timedelta(hours=1), 24)


@pytest.mark.skipif(not config.RAIN_OUT.exists(), reason="forecast runs not on this machine")
def test_every_valid_live_bundle_still_passes_unchanged():
    problems = []
    runs = data.discover_runs(problems=problems)
    assert len(runs) >= 4 and problems == []
    for r in runs:
        s, e = local_day_window(date.fromisoformat(r.window_local_date))
        assert (r.rain_meta["window_start_utc"], r.rain_meta["window_end_utc"]) == (fmt(s), fmt(e))


# ============================================================ AUD3-F02: completion-manifest contract
def paths(d):
    return d["rain"] / f"{STEM_A}.tif", d["runoff"] / f"{Q_STEM_A}.tif"


def edit_manifest(d, change):
    mp = manifest_path(paths(d)[0])
    m = json.loads(mp.read_text())
    change(m)
    mp.write_text(json.dumps(m), encoding="utf-8")


def refused(d, match):
    with pytest.raises(BundleError, match=match):
        validate_published(*paths(d))


def test_the_published_fixture_manifest_has_every_role_and_the_archive(dirs, with_a):
    b = validate_published(*paths(dirs))
    assert set(b["completion"]["files"]) == set(REQUIRED_ROLES) | set(SCREENING_ROLES)
    assert b["completion"]["screening"] is True and set(b["completion"]["dirs"]) == {"archive_run"}


@pytest.mark.parametrize("role", ["rain_pointid_metadata", "rain_pointid_raster", "rain_points", "rain_raster"])
def test_a_missing_required_role_is_refused(dirs, with_a, role):
    edit_manifest(dirs, lambda m: m["files"].pop(role))
    refused(dirs, "required roles")


def test_the_audit_case_core_only_screening_true_no_archive_is_refused_and_does_not_crash_the_refresh(
        dirs, small_S, with_a):
    def core_only(m):
        m["files"] = {r: m["files"][r] for r in ("rain_raster", "rain_metadata", "runoff_raster", "runoff_metadata")}
        m["dirs"] = {}
    edit_manifest(dirs, core_only)
    refused(dirs, "required roles")
    assert data.discover_runs(dirs["rain"], dirs["runoff"]) == []
    rep = run(dirs, small_S, FakeOpenMeteo(), now=NEXT_HOUR, screening=True)   # no KeyError, no clash loop
    assert rep["status"] == "published", rep
    assert rep["damaged_bundles"][0]["state"] == "manifest_invalid"
    assert rep["damaged_bundles"][0]["action"] == "quarantined"


@pytest.mark.parametrize("change, match", [
    (lambda m: m["dirs"].clear(), "folder entries"),
    (lambda m: m["dirs"].update(extra={"path": "x", "manifest_sha256": "0" * 64}), "folder entries"),
    (lambda m: m["files"].pop("screening_gpkg"), "screening=true but lists only"),
    (lambda m: m.update(screening=False), "screening=false but lists"),
    (lambda m: m.pop("screening"), "boolean 'screening'"),
    (lambda m: m["files"].update(extra=m["files"]["rain_points"]), "unknown roles"),
    (lambda m: m["files"]["rain_points"].update(path="C:/elsewhere/x_points.csv"), "malformed"),
    (lambda m: m["files"]["rain_points"].update(path="/abs/x_points.csv"), "malformed"),
    (lambda m: m["files"]["rain_points"].update(path="other_points.csv"), "names another file"),
    (lambda m: m["files"]["rain_points"].update(sha256="xyz"), "malformed"),
    (lambda m: m["files"]["rain_points"].update(size="12"), "malformed"),
    (lambda m: m["dirs"]["archive_run"].update(path="../archive/another_download"), "not the download named"),
    (lambda m: m.update(run_id="another"), "differs from the metadata"),
])
def test_malformed_or_inconsistent_manifests_are_refused(dirs, with_a, change, match):
    edit_manifest(dirs, change)
    refused(dirs, match)


def test_duplicate_keys_in_the_manifest_are_refused(dirs, with_a):
    mp = manifest_path(paths(dirs)[0])
    text = mp.read_text()
    mp.write_text(text.replace('"status": "complete",', '"status": "complete", "status": "complete",', 1))
    refused(dirs, "duplicate key")


def test_archive_missing_a_raw_batch_is_refused(dirs, with_a):
    raw = next((dirs["archive"]).glob("*/raw/batch_000.json"))
    raw.unlink()
    refused(dirs, "raw batches")


def test_the_writer_refuses_to_write_an_incomplete_manifest(dirs, with_a, tmp_path):
    files = rf.bundle_files(STEM_A, dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"])
    arch = next(p for p in dirs["archive"].iterdir() if p.is_dir())
    info = {"run_id": "r", "init_utc": "x", "window_local_date": TOMORROW, "model": "ecmwf_ifs"}
    with pytest.raises(BundleError, match="incomplete completion manifest"):
        write_completion(paths(dirs)[0], {r: files[r] for r in REQUIRED_ROLES}, {"archive_run": arch},
                         info | {"screening": True})
    with pytest.raises(BundleError, match="incomplete completion manifest"):
        write_completion(paths(dirs)[0], files, {}, info | {"screening": True})
    with pytest.raises(BundleError, match="incomplete completion manifest"):
        write_completion(paths(dirs)[0], {r: files[r] for r in ("rain_raster",)}, {"archive_run": arch},
                         info | {"screening": False})


def test_restore_screening_guard_gives_a_classified_error_not_a_key_error(dirs, small_S, with_a):
    run_ = rf._published_runs_for(TOMORROW, dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"])[0]
    run_["completion"] = {k: v for k, v in run_["completion"].items() if k != "dirs"}
    run_["files"]["screening_csv"].unlink()
    report = {"published_files": [], "warnings": []}
    with pytest.raises(BundleError, match="no archive_run entry"):
        rf._restore_screening(run_, report, dirs["archive"].parent / "_refresh_staging", NOW, small_S)


# ============================================================ AUD3-F03: recovery of damaged bundles
def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def roles(d):
    return rf.bundle_files(STEM_A, d["rain"], d["runoff"], d["results"], d["processed"])


def quarantine(d):
    return d["archive"].parent / "_refresh_staging" / "_quarantine"


def corrupt(p):
    Path(p).write_bytes(b"not a GeoTIFF any more")


def edit_json(p, **kw):
    m = json.loads(Path(p).read_text())
    Path(p).write_text(json.dumps(m | kw), encoding="utf-8")


DAMAGE = {
    "missing screening CSV": (lambda f: f["screening_csv"].unlink(), "screening_damaged", "screening_rebuilt"),
    "missing GeoPackage": (lambda f: f["screening_gpkg"].unlink(), "screening_damaged", "screening_rebuilt"),
    "changed screening CSV": (lambda f: f["screening_csv"].write_text("edited"), "screening_damaged",
                              "screening_rebuilt"),
    "corrupted R raster": (lambda f: corrupt(f["rain_raster"]), "core_damaged", "core_restored_from_archive"),
    "missing Q raster": (lambda f: f["runoff_raster"].unlink(), "core_damaged", "core_restored_from_archive"),
    "altered Q provenance": (lambda f: edit_json(f["runoff_metadata"], init_utc="2026-12-11T00:00Z"),
                             "core_damaged", "core_restored_from_archive"),
    "altered R provenance": (lambda f: edit_json(f["rain_metadata"], window_hours=25), "core_damaged",
                             "core_restored_from_archive"),
    "missing points CSV": (lambda f: f["rain_points"].unlink(), "core_damaged", "core_restored_from_archive"),
    "core and screening damaged": (lambda f: (corrupt(f["rain_raster"]), f["screening_gpkg"].unlink()),
                                   "core_damaged", "core_restored_from_archive"),
}


@pytest.mark.parametrize("case", list(DAMAGE))
def test_damaged_bundle_is_refused_by_readers_then_repaired_without_new_identity(dirs, small_S, with_a, case,
                                                                                  tmp_path):
    damage, state, action = DAMAGE[case]
    f = roles(dirs)
    backup = tmp_path / "published_copy"
    backup.mkdir()
    for r in REQUIRED_ROLES:
        shutil.copy2(f[r], backup / f[r].name)
    published_utc = json.loads(manifest_path(f["rain_raster"]).read_text())["published_utc"]
    damage(f)
    problems = []
    assert data.discover_runs(dirs["rain"], dirs["runoff"], problems) == []        # readers stay strict
    assert problems and select_fails(dirs)
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)                      # same model run, same hour
    assert rep["status"] == "up_to_date", rep                                       # no clash loop
    e = rep["damaged_bundles"][0]
    assert (e["stem"], e["state"], e["action"]) == (STEM_A, state, action), e
    b = validate_published(*paths(dirs))
    assert b["run_id"] == with_a["run_id"]                                          # same run identity
    for r in REQUIRED_ROLES:                         # same values, grid and provenance as published
        assert rf.equivalent(backup / f[r].name, f[r]), r
    assert all(f[r].exists() for r in SCREENING_ROLES)
    assert b["completion"]["repaired_utc"] and b["completion"]["published_utc"] == published_utc
    damaged_existing = [r for r, why in e["problems"].items() if r in f and why == "changed since publication"]
    for r in damaged_existing:                                                      # never deleted
        assert any(quarantine(dirs).rglob(f[r].name)), r
    sel = data.select_forecast(now=NOW, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"],
                               pointer_path=dirs["pointer"])
    assert sel["ok"] and sel["run"].run_id == with_a["run_id"]
    again = run(dirs, small_S, FakeOpenMeteo(), screening=True)                     # repeated attempt: clean
    assert again["status"] == "up_to_date" and "damaged_bundles" not in again


def select_fails(d):
    return not data.select_forecast(now=NOW, rain_dir=d["rain"], runoff_dir=d["runoff"],
                                    pointer_path=d["pointer"])["ok"]


def test_core_damage_with_a_damaged_archive_is_quarantined_and_never_fabricated(dirs, small_S, with_a):
    f = roles(dirs)
    corrupt(f["rain_raster"])
    arch = next(p for p in dirs["archive"].iterdir() if p.is_dir())
    next(arch.glob("raw/batch_*.json")).unlink()
    rep = run(dirs, small_S, FakeOpenMeteo(), now=NEXT_HOUR, screening=True)
    e = rep["damaged_bundles"][0]
    assert e["state"] == "core_damaged" and e["action"] == "quarantined_not_rebuilt"
    assert "cannot be rebuilt" in e["error"]
    assert any(quarantine(dirs).rglob(manifest_path(f["rain_raster"]).name))       # manifest preserved
    assert arch.exists()                                                            # archive left in place
    # the destination is free: the same model run is published again from a NEW download, under a new,
    # explicitly reported run_id (the request time is part of it); the old one is not reused
    assert rep["status"] == "published", rep
    assert rep["run_id"] != with_a["run_id"] and rep["model_run_utc"] == "2026-12-11T06:00Z"


def test_core_damage_whose_rebuild_differs_from_the_surviving_files_is_not_substituted(dirs, small_S, with_a):
    """The archived raw answers were altered (their manifest.json was not): the rebuild gives other rain than
    the surviving published R, so nothing rebuilt is substituted and the bundle is quarantined."""
    f = roles(dirs)
    f["rain_points"].unlink()
    arch = next(p for p in dirs["archive"].iterdir() if p.is_dir())
    for raw in arch.glob("raw/batch_*.json"):
        b = json.loads(raw.read_text())
        for loc in b["response"]:
            loc["hourly"]["precipitation"] = [(v or 0) + 5.0 for v in loc["hourly"]["precipitation"]]
        raw.write_text(json.dumps(b), encoding="utf-8")
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    e = rep["damaged_bundles"][0]
    assert e["action"] == "quarantined_not_rebuilt" and "does not reproduce" in e["error"], e
    assert not f["rain_raster"].exists() and any(quarantine(dirs).rglob(f["rain_raster"].name))


def test_invalid_manifest_is_quarantined_and_the_destination_is_freed(dirs, small_S, with_a):
    manifest_path(roles(dirs)["rain_raster"]).write_text("{not json", encoding="utf-8")
    rep = run(dirs, small_S, FakeOpenMeteo(), now=NEXT_HOUR, screening=True)
    assert rep["damaged_bundles"][0]["action"] == "quarantined" and rep["status"] == "published"
    assert any(quarantine(dirs).rglob(f"{STEM_A}.bundle.json"))


def test_files_as_published_but_refused_by_the_rules_are_left_in_place(dirs, small_S, with_a, monkeypatch):
    def strict(*a, **k):
        raise BundleError("a rule added after publication")
    monkeypatch.setattr(rf, "validate_bundle", strict)
    c = rf.classify_bundle(*paths(dirs))
    assert c["state"] == "rule_violation"
    before = sorted(p.name for p in dirs["rain"].iterdir())
    out = rf.recover_damaged(dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"],
                             dirs["archive"].parent / "_refresh_staging", NOW, S=small_S)
    assert out[0]["action"] == "left_in_place" and sorted(p.name for p in dirs["rain"].iterdir()) == before


def test_failed_screening_repair_is_reported_retried_and_never_blocks_for_ever(dirs, small_S, with_a, monkeypatch):
    roles(dirs)["screening_gpkg"].unlink()

    def failing(*a, **k):
        raise RuntimeError("school layer unreadable")
    monkeypatch.setattr(rf, "_screening", failing)
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "failed"                                                # reported, never up_to_date
    assert rep["damaged_bundles"][0]["action"] == "repair_failed_left_in_place"
    assert "school layer unreadable" in rep["damaged_bundles"][0]["error"]
    assert manifest_path(paths(dirs)[0]).exists()                                   # nothing moved
    monkeypatch.setattr(rf, "_screening", fake_screening)                           # cause fixed
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "up_to_date" and rep["damaged_bundles"][0]["action"] == "screening_rebuilt"


@pytest.mark.parametrize("where", ["core_move", "screening_manifest"])
def test_interrupted_recovery_stays_invisible_and_is_completed_by_the_next_refresh(dirs, small_S, with_a,
                                                                                    monkeypatch, where):
    f = roles(dirs)
    if where == "core_move":
        corrupt(f["rain_raster"])
        real = rf._move

        def dying(src, dst):
            if Path(dst) == f["rain_raster"]:
                raise Crash()
            real(src, dst)
        monkeypatch.setattr(rf, "_move", dying)
    else:
        f["screening_csv"].unlink()

        def dying(*a, **k):
            raise Crash()
        monkeypatch.setattr(rf, "write_completion", dying)
    with pytest.raises(Crash):
        run(dirs, small_S, FakeOpenMeteo(), screening=True)
    if where == "core_move":                       # the damaged R was quarantined, the new one not yet moved in
        assert data.discover_runs(dirs["rain"], dirs["runoff"]) == []               # still invisible
        assert not roles(dirs)["rain_raster"].exists()
    # (screening: the fake rebuild is byte-identical, so the old manifest already matches again)
    monkeypatch.undo()
    monkeypatch.setattr(rf, "_screening", fake_screening)
    rep = run(dirs, small_S, FakeOpenMeteo(), screening=True)
    assert rep["status"] == "up_to_date", rep
    assert validate_published(*paths(dirs))["run_id"] == with_a["run_id"]


def test_damage_to_one_day_never_touches_the_last_valid_forecast_of_another(dirs, small_S, with_a):
    """Run B for the same day is published later; A's damage is repaired while B stays served and untouched."""
    from test_pre_agent_stabilization import LATER, NEWER, STEM_B
    b = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert b["status"] == "published"
    fb = rf.bundle_files(STEM_B, dirs["rain"], dirs["runoff"], dirs["results"], dirs["processed"])
    b_before = {r: sha(p) for r, p in fb.items()}
    corrupt(roles(dirs)["rain_raster"])
    sel = data.select_forecast(now=LATER, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"],
                               pointer_path=dirs["pointer"])
    assert sel["ok"] and sel["run"].run_id == b["run_id"]
    rep = run(dirs, small_S, FakeOpenMeteo(**NEWER), now=LATER, screening=True)
    assert rep["status"] == "up_to_date" and rep["damaged_bundles"][0]["action"] == "core_restored_from_archive"
    assert {r: sha(p) for r, p in fb.items()} == b_before


# ============================================================ AUD3-F04 details + archived-run warning
def test_no_forecast_details_distinguish_the_h9_cases(dirs, small_S, with_a):
    later = datetime(2026, 12, 20, 9, tzinfo=timezone.utc)
    kw = {"rain_dir": dirs["rain"], "runoff_dir": dirs["runoff"], "pointer_path": dirs["pointer"]}
    tomorrow = data.select_forecast(now=later, **kw)
    assert tomorrow["code"] == "no_forecast" and tomorrow["details"]["requested"] == "tomorrow"
    assert tomorrow["details"]["latest_available"]
    missing_day = data.select_forecast(now=later, forecast_date="2026-12-14", **kw)
    assert missing_day["code"] == "no_forecast" and missing_day["details"]["requested_date"] == "2026-12-14"
    unknown = data.select_forecast(now=later, run_id="no_such_run", **kw)
    assert unknown["code"] == "no_forecast" and unknown["details"]["requested_run_id"] == "no_such_run"
    both = data.select_forecast(now=later, run_id=with_a["run_id"], forecast_date="2026-12-13", **kw)
    assert both["code"] == "invalid_input" and both["details"]["run_forecast_day"] == TOMORROW


def test_a_newer_provider_run_is_not_suggested_for_a_historical_day(dirs, small_S, with_a):
    path = dirs["processed"] / config.FORECAST_STATUS_NAME
    st = json.loads(path.read_text())
    path.write_text(json.dumps(st | {"provider_latest_run_utc": "2026-12-15T00:00Z",
                                     "provider_checked_utc": "2026-12-15T06:30Z"}), encoding="utf-8")
    later = datetime(2026, 12, 15, 7, tzinfo=timezone.utc)
    sel = data.select_forecast(now=later, run_id=with_a["run_id"], rain_dir=dirs["rain"],
                               runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    assert sel["ok"] and "forecast_archived" in sel["warnings"]
    assert "forecast_newer_model_run_exists" not in sel["warnings"]
    p = sel["freshness_info"]["provider"]
    assert p["newer_run_on_provider"] is True and p["newer_run_applies_to_this_day"] is False
    assert "cannot replace this forecast" in p["note"]
    # the same provider fact for a day that has not started is still a warning
    sel = data.select_forecast(now=datetime(2026, 12, 11, 19, 5, tzinfo=timezone.utc), rain_dir=dirs["rain"],
                               runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    assert sel["freshness"]["status"] == "tomorrow" and "forecast_newer_model_run_exists" in sel["warnings"]
    assert sel["freshness_info"]["provider"]["newer_run_applies_to_this_day"] is True
