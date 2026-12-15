"""Step 5.1: tests for src/schools.py (I1, I2, coverage) with synthetic grids and known answers."""
import numpy as np
import pytest

from src import config
from src.runoff import scs_runoff
import json

import pandas as pd
import rasterio

from src.grid import master_profile, read_raster
from src.schools import (SCREENING_COLUMNS, coverage_status, i1_values, neighbourhood_stats, run_name,
                         sample_cells, screening_for_run, screening_table, window_offsets)
from src.screening import runoff_status


def test_window_sizes_match_decision_review():
    assert len(window_offsets(250)[0]) == 21
    assert len(window_offsets(500)[0]) == 81


def test_window_is_symmetric_and_contains_centre():
    dr, dc = window_offsets(250)
    assert {(0, 0), (2, 0), (0, -2), (1, 2)} <= set(zip(dr, dc))
    assert (3, 0) not in set(zip(dr, dc))           # 300 m > 250 m
    assert sorted(zip(dr, dc)) == sorted(zip(-dr, -dc))


def test_sample_cells_outside_grid_is_nan():
    g = np.arange(12, dtype=float).reshape(3, 4)
    assert np.array_equal(sample_cells(g, [0, 2], [1, 3]), [1.0, 11.0])
    assert np.isnan(sample_cells(g, [-1], [0])[0])
    assert np.isnan(sample_cells(g, [3], [0])[0])


@pytest.mark.parametrize("pct, expected", [(100, "ok"), (80, "ok"), (79.9, "partial"), (50, "partial"),
                                           (49.9, "insufficient"), (0, "insufficient")])
def test_coverage_status_a4(pct, expected):
    assert coverage_status([pct])[0] == expected


def test_uniform_runoff_known_answer():
    Q = np.full((30, 30), 2.0)
    s = neighbourhood_stats(Q, [15], [15], 500).iloc[0]
    assert (s["Q_mean_500"], s["Q_max_500"], s["pct_runoff_500"]) == (2.0, 2.0, 100.0)
    assert (s["n_valid_500"], s["pct_valid_500"], s["coverage_500"]) == (81, 100.0, "ok")


def test_one_wet_cell_at_200_m():
    Q = np.zeros((30, 30)); Q[15, 17] = 21.0           # 200 m east of the school cell
    s = neighbourhood_stats(Q, [15], [15], 250).iloc[0]
    assert s["Q_mean_250"] == pytest.approx(1.0)       # 21 mm / 21 cells
    assert s["Q_max_250"] == 21.0
    assert s["pct_runoff_250"] == pytest.approx(100 / 21)


def test_nodata_is_not_zero_and_coverage_drops():
    Q = np.full((30, 30), 1.0)
    Q[10:21, 10:15] = np.nan                           # the western part of the 500 m window
    s = neighbourhood_stats(Q, [15], [15], 500).iloc[0]
    assert s["n_valid_500"] < 81 and s["Q_mean_500"] == 1.0   # NaN cells are left out, not counted as 0
    assert s["coverage_500"] == coverage_status([s["pct_valid_500"]])[0]


def test_insufficient_coverage_reports_no_statistics():
    Q = np.full((30, 30), np.nan); Q[15, 15] = 5.0
    s = neighbourhood_stats(Q, [15], [15], 250).iloc[0]
    assert s["coverage_250"] == "insufficient" and s["n_valid_250"] == 1
    assert np.isnan(s["Q_mean_250"]) and np.isnan(s["Q_max_250"]) and np.isnan(s["pct_runoff_250"])


def test_grid_edge_cells_count_as_not_valid():
    s = neighbourhood_stats(np.ones((30, 30)), [0], [0], 250).iloc[0]
    assert s["n_valid_250"] == 8                       # window cells with row and col offsets >= 0
    assert s["coverage_250"] == "insufficient"


def test_school_outside_grid():
    s = neighbourhood_stats(np.ones((30, 30)), [-1], [-1], 500).iloc[0]
    assert s["n_valid_500"] == 0 and s["coverage_500"] == "insufficient"


def test_i1_values_and_t12():
    S = np.array([[90.0, 400.0], [np.nan, 200.0]])
    R = np.full((2, 2), 50.0)
    Q = scs_runoff(R, S)
    F = np.array([[5.65, 5.66], [3.0, np.nan]])
    t = i1_values([0, 0, 1, 1], [0, 1, 0, 1], R, S, Q, F)
    assert np.allclose(t["Ia_mm"], [18.0, 80.0, np.nan, 40.0], equal_nan=True)
    assert np.allclose(t["Q_mm"], scs_runoff(t["R_mm"], t["S_mm"]), equal_nan=True)
    assert list(t["fhi_class"]) == [4, 5, 1, 0]         # 5.65 = break -> lower class (T2)
    assert list(t["data_status"]) == ["ok", "ok", "nodata: S, Q", "nodata: fhi"]


def test_i1_q_is_zero_below_ia():
    S = np.full((1, 1), 300.0)                         # Ia = 60 mm
    t = i1_values([0], [0], np.full((1, 1), 59.0), S, scs_runoff(59.0, S), np.full((1, 1), 5.0))
    assert t.loc[0, "Q_mm"] == 0 and t.loc[0, "Ia_mm"] == pytest.approx(60.0)


# --- H6 final schema (14 Dec): coverage_<r>, window_local_date, runoff_status ------------------------

def _schools(rows, cols):
    n = len(rows)
    return pd.DataFrame({"school_id": [f"T-{i}" for i in range(n)], "source_id": ["0"] * n,
                         "name_ar": ["a"] * n, "name_en": ["a"] * n, "authority_inferred": ["government"] * n,
                         "directorate": ["Nablus"] * n, "row": rows, "col": cols})


def _grids(q_value):
    S = np.full((30, 30), 100.0)
    Q = np.full((30, 30), q_value)
    R = np.full((30, 30), 10.0)
    F = np.full((30, 30), 5.0)
    return R, S, Q, F


def test_schema_is_frozen_and_ordered():
    t = screening_table(_schools([15], [15]), *_grids(0.0)[:2], _grids(0.0)[2], _grids(0.0)[3], "TEST_x")
    assert list(t.columns) == SCREENING_COLUMNS
    assert "status_250" not in t.columns and "status_500" not in t.columns
    assert SCREENING_COLUMNS[-1] == "runoff_status"
    assert SCREENING_COLUMNS.index("window_local_date") == SCREENING_COLUMNS.index("run") + 1


def test_window_local_date_empty_for_scenarios_and_set_for_forecasts():
    R, S, Q, F = _grids(0.0)
    assert screening_table(_schools([15], [15]), R, S, Q, F, "TEST_x").loc[0, "window_local_date"] == ""
    t = screening_table(_schools([15], [15]), R, S, Q, F, "ecmwf_ifs_x", "2026-12-15")
    assert t.loc[0, "window_local_date"] == "2026-12-15"


def test_runoff_status_column_follows_t13_rules():
    R, S, Q, F = _grids(0.0)
    Q[15, 15] = 3.0                                   # runoff at school A's own cell
    Q[5, 7] = 1.0                                     # one wet cell 200 m from school B (5, 5)
    Q[20:30, 20:30] = np.nan                          # school C (25, 25) mostly NoData
    t = screening_table(_schools([15, 5, 12, 25], [15, 5, 2, 25]), R, S, Q, F, "TEST_x")
    assert list(t["runoff_status"]) == ["runoff_at_school", "runoff_nearby", "no_modelled_runoff",
                                        "insufficient_data"]
    for _, r in t.iterrows():                         # same answer as the T13 function, row by row
        assert r["runoff_status"] == runoff_status(r["Q_mm"], r["pct_runoff_500"], r["coverage_500"])


@pytest.mark.parametrize("name, expected", [
    ("wb_Q_ecmwf_ifs_2026121206_for20261213.tif", "ecmwf_ifs_2026121206_for20261213"),
    ("TEST_wb_Q_uniform80.tif", "TEST_uniform80"),
])
def test_run_name(name, expected):
    assert run_name(name) == expected


def test_run_name_rejects_other_files():
    with pytest.raises(ValueError):
        run_name("wb_R_ecmwf_ifs_2026121206_for20261213.tif")


# Full provenance of a forecast run (AUD2-F05, 15 Dec: R and Q must carry it; legacy rules for runs before 15 Dec)
PROV = {"run_id": "ecmwf_ifs_2026121406_req20261214T1000Z", "model": "ecmwf_ifs", "init_utc": "2026-12-14T06:00Z",
        "window_local_date": "2026-12-15", "window_start_utc": "2026-12-14T22:00Z",
        "window_end_utc": "2026-12-15T22:00Z", "window_hours": 24, "timezone": "Asia/Hebron"}


def _write(path, values, meta):
    with rasterio.open(path, "w", **master_profile()) as dst:
        dst.write(values.astype("float32"), 1)
    path.with_suffix(".json").write_text(json.dumps(meta), encoding="utf-8")


def test_screening_for_run_reads_any_new_forecast(tmp_path):
    """A new forecast run needs no code change: names and the local day come from the files."""
    shape = (config.GRID_HEIGHT, config.GRID_WIDTH)
    S, F = np.full(shape, 100.0), np.full(shape, 5.0)
    R = np.full(shape, 30.0)                          # Ia = 20 mm -> Q > 0 everywhere
    Q = scs_runoff(R, S)
    r_path = tmp_path / "wb_R_ecmwf_ifs_2026121406_for20261215.tif"
    q_path = tmp_path / "wb_Q_ecmwf_ifs_2026121406_for20261215.tif"
    _write(r_path, R, PROV)
    _write(q_path, Q, PROV | {"R_source": r_path.name})
    t = screening_for_run(r_path, q_path, schools=_schools([100, 600], [100, 300]), S=S, F=F)
    assert list(t.columns) == SCREENING_COLUMNS
    assert set(t["run"]) == {"ecmwf_ifs_2026121406_for20261215"}
    assert set(t["window_local_date"]) == {"2026-12-15"}
    assert set(t["runoff_status"]) == {"runoff_at_school"}
    assert np.allclose(t["Q_mm"], scs_runoff(30.0, 100.0))


def test_screening_for_run_refuses_mismatched_r_and_q(tmp_path):
    shape = (config.GRID_HEIGHT, config.GRID_WIDTH)
    r_path, q_path = tmp_path / "wb_R_a.tif", tmp_path / "wb_Q_b.tif"
    _write(r_path, np.zeros(shape), {})
    _write(q_path, np.zeros(shape), {"R_source": "wb_R_other.tif"})
    with pytest.raises(ValueError):
        screening_for_run(r_path, q_path, schools=_schools([1], [1]), S=np.zeros(shape), F=np.zeros(shape))


def test_screening_for_run_refuses_off_grid_raster(tmp_path):
    prof = master_profile() | {"width": 10, "height": 10}
    r_path, q_path = tmp_path / "wb_R_a.tif", tmp_path / "wb_Q_a.tif"
    for p in (r_path, q_path):
        with rasterio.open(p, "w", **prof) as dst:
            dst.write(np.zeros((10, 10), "float32"), 1)
    with pytest.raises(ValueError):
        screening_for_run(r_path, q_path, schools=_schools([1], [1]), S=np.zeros((1, 1)), F=np.zeros((1, 1)))


def test_screening_for_run_refuses_runoff_without_metadata(tmp_path):
    """F01 (15 Dec): a forecast Q whose .json is missing cannot be checked, so it is refused."""
    shape = (config.GRID_HEIGHT, config.GRID_WIDTH)
    r_path, q_path = tmp_path / "wb_R_ecmwf_ifs_x_for20261215.tif", tmp_path / "wb_Q_ecmwf_ifs_x_for20261215.tif"
    _write(r_path, np.zeros(shape), {"window_local_date": "2026-12-15"})
    with rasterio.open(q_path, "w", **master_profile()) as dst:
        dst.write(np.zeros(shape, "float32"), 1)
    with pytest.raises(ValueError, match="metadata file missing"):
        screening_for_run(r_path, q_path, schools=_schools([1], [1]), S=np.zeros(shape), F=np.zeros(shape))


def test_screening_for_run_refuses_rain_and_runoff_of_different_days(tmp_path):
    shape = (config.GRID_HEIGHT, config.GRID_WIDTH)
    r_path, q_path = tmp_path / "wb_R_ecmwf_ifs_x_for20261215.tif", tmp_path / "wb_Q_ecmwf_ifs_x_for20261215.tif"
    _write(r_path, np.zeros(shape), PROV)
    _write(q_path, np.zeros(shape), PROV | {"window_local_date": "2026-12-16", "R_source": r_path.name})
    with pytest.raises(ValueError, match="window_local_date"):
        screening_for_run(r_path, q_path, schools=_schools([1], [1]), S=np.zeros(shape), F=np.zeros(shape))
