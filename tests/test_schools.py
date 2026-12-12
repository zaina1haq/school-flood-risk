"""Step 5.1: tests for src/schools.py (I1, I2, coverage) with synthetic grids and known answers."""
import numpy as np
import pytest

from src import config
from src.runoff import scs_runoff
from src.schools import coverage_status, i1_values, neighbourhood_stats, sample_cells, window_offsets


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
    assert (s["n_valid_500"], s["pct_valid_500"], s["status_500"]) == (81, 100.0, "ok")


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
    assert s["status_500"] == coverage_status([s["pct_valid_500"]])[0]


def test_insufficient_coverage_reports_no_statistics():
    Q = np.full((30, 30), np.nan); Q[15, 15] = 5.0
    s = neighbourhood_stats(Q, [15], [15], 250).iloc[0]
    assert s["status_250"] == "insufficient" and s["n_valid_250"] == 1
    assert np.isnan(s["Q_mean_250"]) and np.isnan(s["Q_max_250"]) and np.isnan(s["pct_runoff_250"])


def test_grid_edge_cells_count_as_not_valid():
    s = neighbourhood_stats(np.ones((30, 30)), [0], [0], 250).iloc[0]
    assert s["n_valid_250"] == 8                       # window cells with row and col offsets >= 0
    assert s["status_250"] == "insufficient"


def test_school_outside_grid():
    s = neighbourhood_stats(np.ones((30, 30)), [-1], [-1], 500).iloc[0]
    assert s["n_valid_500"] == 0 and s["status_500"] == "insufficient"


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
