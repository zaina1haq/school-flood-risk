"""Tests for src/runoff.py (team decisions T4, T5)."""
import json
import subprocess

import numpy as np
import pytest
import rasterio
from rasterio.transform import Affine

from src import config, runoff
from src.grid import master_profile, read_raster
from src.runoff import runoff_raster, scs_runoff, uniform_rain, write_raster


# --- The equation ------------------------------------------------------------

@pytest.mark.parametrize("R, S, expected", [   # results/runoff_hand_checks.csv (nb 03)
    (30, 200, 0.00), (100, 200, 13.85), (80, 212, 5.66),
    (80, 90, 25.29), (50, 90, 8.39), (80, 946, 0.00),
])
def test_hand_checks(R, S, expected):
    assert float(scs_runoff(R, S)) == pytest.approx(expected, abs=0.01)


def test_threshold_exactly_ia_gives_zero():
    S = np.array([90.0, 212.0, 946.0])
    assert np.all(scs_runoff(0.2 * S, S) == 0.0)


def test_rain_below_ia_gives_zero():
    S = np.array([90.0, 212.0, 946.0])
    assert np.all(scs_runoff(0.2 * S - 0.1, S) == 0.0)
    assert np.all(scs_runoff(0.0, S) == 0.0)


def test_runoff_between_zero_and_rain():
    R, S = np.meshgrid(np.linspace(0.1, 400, 200), np.linspace(1, 946, 200))
    Q = scs_runoff(R, S)
    assert np.all(Q >= 0) and np.all(Q < R)


def test_monotonic():
    R = np.linspace(0, 400, 2001)
    for S in (90, 212, 946):
        assert np.all(np.diff(scs_runoff(R, S)) >= 0)            # more rain -> more runoff
    S = np.linspace(1, 946, 2001)
    assert np.all(np.diff(scs_runoff(120, S)) <= 0)              # more retention -> less runoff


def test_nan_stays_nan_never_zero():
    Q = scs_runoff(np.array([80.0, np.nan, 10.0]), np.array([np.nan, 212.0, 212.0]))
    assert np.isnan(Q[0]) and np.isnan(Q[1])     # NoData in either input -> NaN
    assert Q[2] == 0.0                            # a real "no runoff" is still 0


def test_negative_input_is_an_error():
    with pytest.raises(ValueError):
        scs_runoff(-1, 200)
    with pytest.raises(ValueError):
        scs_runoff(50, -5)


def test_uint16_s_is_safe():
    # S is stored as uint16; (R - Ia) etc. must be computed in float, not wrapped integers
    assert float(scs_runoff(np.uint16(100), np.uint16(200))) == pytest.approx(13.85, abs=0.01)


# --- Rasters -----------------------------------------------------------------

def test_grid_mismatch_is_an_error():
    good = master_profile()
    shifted = {**good, "transform": good["transform"] @ Affine.translation(1, 0)}
    R = uniform_rain(80)
    with pytest.raises(ValueError):
        runoff_raster(R, shifted, R, good)
    with pytest.raises(ValueError):
        runoff_raster(R, good, R[:-1], good)


def test_write_raster_round_trip(tmp_path):
    values = uniform_rain(12.5)
    values[0, 0] = np.nan
    path = tmp_path / "x.tif"
    write_raster(path, values, {"scenario": "unit test", "storm_mm": 12.5})
    back, profile = read_raster(path)
    assert np.isnan(back[0, 0]) and back[1, 1] == 12.5
    with rasterio.open(path) as src:
        assert src.tags()["scenario"] == "unit test"
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    assert meta["storm_mm"] == 12.5 and meta["crs"] == config.CRS and "created_utc" in meta


def test_git_commit_is_read_without_opening_a_terminal(monkeypatch):
    """The scheduled refresh runs under pythonw (no console), where a plain git call opens a terminal window."""
    calls, real_run = [], subprocess.run

    def spy(*args, **kwargs):
        calls.append(kwargs)
        return real_run(*args, **kwargs)

    monkeypatch.setattr(runoff.subprocess, "run", spy)
    commit = runoff._git_commit()
    head = real_run(["git", "rev-parse", "--short", "HEAD"], cwd=config.ROOT, capture_output=True, text=True).stdout.strip()
    assert commit == (head or "unknown")
    assert len(calls) == 1 and calls[0]["creationflags"] == getattr(subprocess, "CREATE_NO_WINDOW", 0)


def test_write_raster_rejects_wrong_shape(tmp_path):
    with pytest.raises(ValueError):
        write_raster(tmp_path / "bad.tif", np.zeros((10, 10)))


# --- Regression on the real S raster (nb 03 values) ---------------------------

@pytest.fixture(scope="module")
def s_raster():
    return read_raster(config.S_PATH)


@pytest.mark.data
def test_uniform_80mm_mean(s_raster):
    S, profile = s_raster
    Q = runoff_raster(uniform_rain(80), master_profile(), S, profile)
    assert np.nanmean(Q) == pytest.approx(5.34, abs=0.005)
    assert np.array_equal(np.isnan(Q), np.isnan(S))    # NaN exactly where S is NoData


@pytest.mark.data
@pytest.mark.parametrize("P, mean_q, pct_runoff", [   # results/runoff_scenarios.csv, dry rows
    (20, 0.0, 4.7), (40, 0.3, 17.4), (60, 1.8, 68.7),
    (80, 5.3, 91.8), (100, 10.8, 92.1), (160, 35.7, 92.8),
])
def test_dry_scenarios(s_raster, P, mean_q, pct_runoff):
    S, _ = s_raster
    Q = scs_runoff(P, S)
    valid = Q[np.isfinite(Q)]
    assert round(float(valid.mean()), 1) == mean_q
    assert round(100 * float((valid > 0).mean()), 1) == pct_runoff


# --- Area summary helpers --------------------------------------------------------------

def test_runoff_summary_small_case():
    from src.runoff import runoff_summary
    R = np.array([[80.0, 80.0], [10.0, np.nan]])
    S = np.array([[212.0, 90.0], [212.0, 212.0]])
    Q = scs_runoff(R, S)
    s = runoff_summary(R, S, Q)
    assert s["valid_cells"] == 3 and s["cells_with_runoff"] == 2
    assert s["cells_rain_above_Ia"] == 2
    assert s["min_Ia_mm"] == 18.0 and s["max_R_minus_Ia_mm"] == 62.0        # 80 - 0.2 * 90
    assert s["max_Q_mm"] == pytest.approx(25.29, abs=0.01)
    assert s["runoff_volume_m3"] == pytest.approx((5.66 + 25.29) * 10, abs=1)   # 1 mm on 1 cell = 10 m3


def test_ia_and_shortfall_when_dry():
    from src.runoff import initial_abstraction, runoff_summary
    S = np.array([[90.0, 212.0, np.nan]])
    assert np.allclose(initial_abstraction(S)[0, :2], [18.0, 42.4]) and np.isnan(initial_abstraction(S)[0, 2])
    R = np.array([[1.7, 0.5, 1.0]])
    s = runoff_summary(R, S, scs_runoff(R, S))
    assert s["cells_with_runoff"] == 0 and s["max_R_minus_Ia_mm"] == pytest.approx(-16.3)


@pytest.mark.data
def test_run_uniform_80mm(s_raster):
    from src.runoff import run_uniform, runoff_summary
    S, profile = s_raster
    Q = run_uniform(80, S, profile)
    s = runoff_summary(uniform_rain(80), S, Q)
    assert s["mean_Q_mm"] == 5.34 and s["pct_cells_with_runoff"] == 91.8
