"""Step 8.2: tests for src/refresh.py (automatic forecast refresh) with a FAKE Open-Meteo (no internet)."""
import os
import subprocess
import sys
import hashlib
import json
from datetime import datetime, timezone

import numpy as np
import pytest
import requests

from src import config, refresh as rf
from src.grid import master_profile, read_raster
from src.runoff import scs_runoff
from test_rain import FakeOpenMeteo, FakeResponse, no_sleep

NOW = datetime(2026, 12, 11, 13, 5, tzinfo=timezone.utc)      # run 06 UTC available since 12:00
TOMORROW = "2026-12-12"


@pytest.fixture
def small_S():
    S = np.full((config.GRID_HEIGHT, config.GRID_WIDTH), np.nan)
    S[600:660, 300:340] = 212.0
    S[630, 320] = np.nan
    return S


@pytest.fixture
def dirs(tmp_path):
    d = {k: tmp_path / k for k in ("archive", "rain", "runoff", "results", "processed")}
    for p in d.values():
        p.mkdir()
    d["pointer"] = tmp_path / "processed" / "forecast_latest.json"
    d["log_path"] = tmp_path / "refresh_log.jsonl"
    return d


def run(dirs, S, session, now=NOW, **kw):
    return rf.refresh(now=now, session=session, sleep=no_sleep, archive=dirs["archive"], rain_out=dirs["rain"],
                      runoff_out=dirs["runoff"], pointer=dirs["pointer"], results=dirs["results"],
                      processed=dirs["processed"], S=S, s_profile=master_profile(),
                      screening=kw.pop("screening", False), log_path=dirs["log_path"], **kw)


def published(dirs):
    return sorted(p.name for k in ("rain", "runoff") for p in dirs[k].iterdir())


class Offline:
    def get(self, *a, **k):
        raise requests.ConnectionError("no network")


class PartialOpenMeteo(FakeOpenMeteo):
    """Every answer misses one hour inside tomorrow's window (a truncated download)."""

    def get(self, url, params=None, timeout=None):
        r = super().get(url, params, timeout)
        if url == config.RAIN_SINGLE_RUN_URL:
            for loc in r._payload:
                loc["hourly"]["precipitation"][30] = None      # 2026-12-12 12:00 UTC, inside the window
        return r


class FailingDownload(FakeOpenMeteo):
    def get(self, url, params=None, timeout=None):
        if url == config.RAIN_SINGLE_RUN_URL and not self.calls:
            self.calls.append(params)
            return FakeResponse(400, {"reason": "bad request"})
        return super().get(url, params, timeout)


# ---------------------------------------------------------------------------------------------
def test_publishes_tomorrow_atomically_with_a_valid_pointer(dirs, small_S):
    from mcp_server import data
    rep = run(dirs, small_S, FakeOpenMeteo())
    assert rep["status"] == "published", rep
    assert rep["target_day"] == TOMORROW and rep["window_hours"] == 24
    assert rep["model_run_utc"] == "2026-12-11T06:00Z"
    assert all(rep["physical_checks"].values())
    assert "staging" not in rep and not any((dirs["archive"].parent / "_refresh_staging").glob("*"))
    stem = "ecmwf_ifs_2026121106_for20261212"
    assert {f"wb_R_{stem}.tif", f"wb_R_{stem}.json", f"wb_Q_{stem}.tif", f"wb_Q_{stem}.json"} <= set(published(dirs))
    # Q is the existing SCS-CN function of the published R and S (no new science)
    R, _ = read_raster(dirs["rain"] / f"wb_R_{stem}.tif")
    Q, _ = read_raster(dirs["runoff"] / f"wb_Q_{stem}.tif")
    expected = scs_runoff(R, small_S)
    assert np.array_equal(np.isnan(Q), np.isnan(expected))
    assert np.allclose(Q[np.isfinite(Q)], expected[np.isfinite(expected)], atol=1e-5)
    # provenance
    qm = json.loads((dirs["runoff"] / f"wb_Q_{stem}.json").read_text())
    assert qm["R_source"] == f"wb_R_{stem}.tif" and qm["window_local_date"] == TOMORROW and qm["ia_ratio"] == 0.2
    manifest = json.loads((dirs["archive"] / rep["run_id"] / "manifest.json").read_text())
    assert manifest["params"]["run"] == "2026-12-11T06:00" and manifest["model"] == "ecmwf_ifs"
    # the MCP server reads the pointer and serves it as TOMORROW's forecast
    run_, problem = data.read_pointer(dirs["pointer"])
    assert problem is None and run_.window_local_date == TOMORROW and run_.found_by == "pointer"
    sel = data.select_forecast(now=NOW, rain_dir=dirs["rain"], runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    assert sel["ok"] and sel["freshness"]["status"] == "tomorrow"
    assert json.loads(dirs["log_path"].read_text().splitlines()[-1])["status"] == "published"


def test_second_call_with_the_same_model_run_downloads_nothing(dirs, small_S):
    run(dirs, small_S, FakeOpenMeteo())
    before = published(dirs)
    fake = FakeOpenMeteo()
    rep = run(dirs, small_S, fake)
    assert rep["status"] == "up_to_date" and fake.calls == [] and published(dirs) == before


def test_newer_model_run_is_published_and_the_older_run_is_preserved(dirs, small_S):
    first = run(dirs, small_S, FakeOpenMeteo())
    old = dirs["rain"] / "wb_R_ecmwf_ifs_2026121106_for20261212.tif"
    digest = hashlib.sha256(old.read_bytes()).hexdigest()
    later = datetime(2026, 12, 11, 19, 5, tzinfo=timezone.utc)      # run 12 UTC available since 18:00
    rep = run(dirs, small_S, FakeOpenMeteo(init=1796968800 + 21600, available=1796968800 + 43200), now=later)
    assert rep["status"] == "published" and rep["model_run_utc"] == "2026-12-11T12:00Z"
    assert hashlib.sha256(old.read_bytes()).hexdigest() == digest            # archived run untouched
    assert (dirs["archive"] / first["run_id"] / "manifest.json").exists()
    assert json.loads(dirs["pointer"].read_text())["run_id"] == rep["run_id"]


def test_offline_without_a_forecast_for_tomorrow_publishes_nothing(dirs, small_S):
    rep = run(dirs, small_S, Offline())
    assert rep["status"] == "no_forecast_available" and "none is substituted" in rep["reason"]
    assert published(dirs) == [] and not dirs["pointer"].exists()


def test_offline_keeps_tomorrows_published_forecast(dirs, small_S):
    first = run(dirs, small_S, FakeOpenMeteo())
    rep = run(dirs, small_S, Offline())
    assert rep["status"] == "kept_existing" and rep["run_id"] == first["run_id"]


def test_old_pointer_is_never_moved_to_present_an_archive_as_tomorrow(dirs, small_S):
    # a forecast for 12 Dec is published; on 12 Dec (tomorrow = 13 Dec) the network is down
    run(dirs, small_S, FakeOpenMeteo())
    pointer_before = dirs["pointer"].read_text()
    rep = run(dirs, small_S, Offline(), now=datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc))
    assert rep["status"] == "no_forecast_available" and rep["target_day"] == "2026-12-13"
    assert dirs["pointer"].read_text() == pointer_before
    from mcp_server import data
    sel = data.select_forecast(now=datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc), rain_dir=dirs["rain"],
                               runoff_dir=dirs["runoff"], pointer_path=dirs["pointer"])
    assert sel["ok"] is False and sel["code"] == "no_forecast"


def test_partial_download_is_not_published(dirs, small_S):
    rep = run(dirs, small_S, PartialOpenMeteo())
    assert rep["status"] == "failed" and "miss hours" in rep["reason"]
    assert published(dirs) == [] and not dirs["pointer"].exists()
    assert rep["staging"] and list(dirs["archive"].iterdir()) == []           # kept in staging for inspection


def test_api_error_during_download_publishes_nothing(dirs, small_S):
    rep = run(dirs, small_S, FailingDownload())
    assert rep["status"] == "failed" and "400" in rep["reason"]
    assert published(dirs) == [] and not dirs["pointer"].exists()


def test_run_that_cannot_cover_tomorrow_is_no_forecast(dirs, small_S):
    # the newest run on the server is 3 days old: tomorrow ends more than 90 h after it
    old = 1796968800 - 3 * 86400
    rep = run(dirs, small_S, FakeOpenMeteo(init=old, available=old + 21600))
    assert rep["status"] == "no_forecast_available" and "90 h" in rep["reason"]
    assert published(dirs) == []


def test_name_clash_never_overwrites_and_never_half_publishes(dirs, small_S):
    stem = "ecmwf_ifs_2026121106_for20261212"
    (dirs["runoff"] / f"wb_Q_{stem}.json").write_text("{}")                 # a foreign file of the same name
    rep = run(dirs, small_S, FakeOpenMeteo())
    assert rep["status"] == "failed" and "never overwritten" in rep["reason"]
    assert published(dirs) == [f"wb_Q_{stem}.json"] and list(dirs["archive"].iterdir()) == []
    assert (dirs["runoff"] / f"wb_Q_{stem}.json").read_text() == "{}" and not dirs["pointer"].exists()


def test_concurrent_refresh_is_refused(dirs, small_S):
    (dirs["archive"] / ".refresh.lock").write_text("{}")
    rep = run(dirs, small_S, FakeOpenMeteo())
    assert rep["status"] == "busy" and published(dirs) == []
    assert (dirs["archive"] / ".refresh.lock").exists()                     # someone else's lock is kept


def test_lock_of_a_killed_refresh_is_replaced_but_a_living_one_is_kept(dirs, small_S):
    lock = dirs["archive"] / ".refresh.lock"
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    lock.write_text(json.dumps({"pid": p.pid}))                             # its process has ended
    assert run(dirs, small_S, FakeOpenMeteo())["status"] == "published" and not lock.exists()
    lock.write_text(json.dumps({"pid": os.getpid()}))                       # this test process is alive
    assert run(dirs, small_S, FakeOpenMeteo())["status"] == "busy" and lock.exists()


def test_lock_is_released_after_a_failure(dirs, small_S):
    run(dirs, small_S, FailingDownload())
    assert not (dirs["archive"] / ".refresh.lock").exists()


def test_daylight_saving_day_has_a_25_hour_window(dirs, small_S):
    now = datetime(2026, 10, 23, 10, 5, tzinfo=timezone.utc)
    init = int(datetime(2026, 10, 23, 6, tzinfo=timezone.utc).timestamp())
    rep = run(dirs, small_S, FakeOpenMeteo(init=init, available=init + 3600), now=now)
    assert rep["status"] == "published" and rep["target_day"] == "2026-10-24" and rep["window_hours"] == 25
    meta = json.loads((dirs["rain"] / "wb_R_ecmwf_ifs_2026102306_for20261024.json").read_text())
    assert meta["window_hours"] == 25


def test_physical_checks_detect_a_wrong_q():
    S = np.array([[100.0, 100.0, np.nan]])
    R = np.array([[50.0, 10.0, 5.0]])
    good = scs_runoff(R, S)
    assert all(rf.physical_checks(np.where(np.isnan(S), np.nan, R), S, good).values())
    bad = good.copy()
    bad[0, 1] = 1.0                                          # runoff although R <= 0.2 S
    assert rf.physical_checks(np.where(np.isnan(S), np.nan, R), S, bad)["Q = 0 where R <= 0.2 S"] is False
    assert rf.physical_checks(R, S, good)["R covers exactly the valid S cells"] is False


def test_cli_exit_codes(monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("refresh_cli", config.ROOT / "scripts" / "refresh_forecast.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(cli, "update_database_list", lambda: {"status": "unchanged"})        # no real database in this test
    for status, code in [("published", 0), ("up_to_date", 0), ("no_forecast_available", 2), ("busy", 3), ("failed", 1)]:
        monkeypatch.setattr(cli, "refresh", lambda screening, s=status: {"status": s})
        assert cli.main([]) == code
    assert '"status"' in capsys.readouterr().out


@pytest.mark.skipif(not (config.S_PATH.exists() and config.FHI_PATH.exists() and config.SCHOOLS_PRIMARY_PATH.exists()),
                    reason="S, FHI or school layer not on this machine")
def test_full_refresh_on_the_real_grid_with_school_screening(dirs):
    S, prof = read_raster(config.S_PATH)
    rep = rf.refresh(now=NOW, session=FakeOpenMeteo(), sleep=no_sleep, archive=dirs["archive"],
                     rain_out=dirs["rain"], runoff_out=dirs["runoff"], pointer=dirs["pointer"],
                     results=dirs["results"], processed=dirs["processed"], S=S, s_profile=prof,
                     screening=True, log_path=dirs["log_path"])
    assert rep["status"] == "published", rep
    assert rep["summary"]["valid_cells"] == 563470 and rep["screening"]["schools"] == 323
    csv = dirs["results"] / "school_screening_nablus_ecmwf_ifs_2026121106_for20261212.csv"
    import pandas as pd
    t = pd.read_csv(csv)
    assert len(t) == 323 and (t.window_local_date == TOMORROW).all() and len(t.columns) == 31
    assert (dirs["processed"] / csv.with_suffix(".gpkg").name).exists()
