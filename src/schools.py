"""School indicators I1 and I2 and the screening table (Step 5.1).

Team decisions: T3 (I1, I2), T5 (NoData is never filled), T10 (FHI and runoff side by side,
no invented score or class), T12 (Ia is reported with R and Q), A3 (I2 window), A4 (I2 coverage),
A7 (a school is its MoE point).

- I1 = the values of the school's own 100 m master-grid cell: R, S, Ia, Q, FHI value and class.
- I2 = runoff generated within 250 m and 500 m: the cells whose CENTRE lies within the radius of
  the school cell's centre (A3), i.e. 21 and 81 cells. Wording: "runoff generated within X m",
  never "runoff reaching the school": nothing is routed.
- Coverage (A4): >= 80 % valid cells -> "ok"; 50-80 % -> "partial"; < 50 % -> "insufficient",
  and then no statistics are reported. Cells outside the grid count as not valid.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from src import config
from src.fhi import classify_fhi, fhi_label
from src.runoff import initial_abstraction


def window_offsets(radius_m: float) -> tuple[np.ndarray, np.ndarray]:
    """Row and column offsets of the cells whose centre is within `radius_m` of the centre cell."""
    k = int(radius_m // config.CELL_SIZE)
    dr, dc = np.mgrid[-k:k + 1, -k:k + 1]
    keep = (dr ** 2 + dc ** 2) * config.CELL_SIZE ** 2 <= radius_m ** 2 + 1e-9
    return dr[keep], dc[keep]


def sample_cells(grid: np.ndarray, row, col) -> np.ndarray:
    """Values of `grid` at cells (row, col). Cells outside the grid (row or col = -1) give NaN."""
    row, col = np.asarray(row, dtype="int64"), np.asarray(col, dtype="int64")
    inside = (row >= 0) & (row < grid.shape[0]) & (col >= 0) & (col < grid.shape[1])
    out = np.full(row.shape, np.nan)
    out[inside] = grid[row[inside], col[inside]]
    return out


def coverage_status(pct_valid) -> np.ndarray:
    """A4: 'ok' (>= 80 % valid), 'partial' (50-80 %), 'insufficient' (< 50 %)."""
    p = np.asarray(pct_valid, dtype="float64")
    return np.select([p >= 100 * config.COVERAGE_OK, p >= 100 * config.COVERAGE_MIN],
                     ["ok", "partial"], "insufficient").astype(object)


def neighbourhood_stats(Q: np.ndarray, row, col, radius_m: float) -> pd.DataFrame:
    """I2 for each school: runoff generated within `radius_m` (columns end in _<radius>).

    Q_mean, Q_max   mm, over the valid cells of the window
    pct_runoff      % of the valid cells with Q > 0
    n_valid         valid cells in the window (of 21 for 250 m, 81 for 500 m)
    pct_valid       100 * n_valid / window size
    status          A4 coverage status; the three statistics are NaN when it is 'insufficient'
    """
    dr, dc = window_offsets(radius_m)
    r = np.asarray(row, dtype="int64")[:, None] + dr[None, :]
    c = np.asarray(col, dtype="int64")[:, None] + dc[None, :]
    outside = (np.asarray(row)[:, None] < 0) | (np.asarray(col)[:, None] < 0)
    vals = sample_cells(Q, np.where(outside, -1, r), np.where(outside, -1, c))
    valid = np.isfinite(vals)
    n_valid = valid.sum(axis=1)
    pct_valid = 100.0 * n_valid / len(dr)
    status = coverage_status(pct_valid)
    use = status != "insufficient"
    with np.errstate(invalid="ignore", divide="ignore"):
        q_mean = np.where(use, np.nansum(vals, axis=1) / n_valid, np.nan)
        q_max = np.where(use, np.nanmax(np.where(valid, vals, -np.inf), axis=1), np.nan)
        pct_runoff = np.where(use, 100.0 * ((vals > 0) & valid).sum(axis=1) / n_valid, np.nan)
    k = int(radius_m)
    return pd.DataFrame({f"Q_mean_{k}": q_mean, f"Q_max_{k}": q_max, f"pct_runoff_{k}": pct_runoff,
                         f"n_valid_{k}": n_valid, f"pct_valid_{k}": pct_valid.round(1), f"status_{k}": status})


def i1_values(row, col, R, S, Q, F) -> pd.DataFrame:
    """I1: values of the school's own cell. `data_status` names the layers with NoData there."""
    out = pd.DataFrame({
        "R_mm": sample_cells(R, row, col),
        "S_mm": sample_cells(S, row, col),
        "Q_mm": sample_cells(Q, row, col),
        "fhi": sample_cells(F, row, col),
    })
    out.insert(2, "Ia_mm", initial_abstraction(out["S_mm"]))
    out["fhi"] = out["fhi"].round(config.FHI_DECIMALS)
    out["fhi_class"] = classify_fhi(out["fhi"])
    out["fhi_class_label"] = fhi_label(out["fhi_class"])
    missing = out[["R_mm", "S_mm", "Q_mm", "fhi"]].isna()
    out["data_status"] = [("nodata: " + ", ".join(m.index[m].str.replace("_mm", ""))) if m.any() else "ok"
                          for _, m in missing.iterrows()]
    return out


def screening_table(schools: pd.DataFrame, R, S, Q, F, run: str,
                    radii=config.I2_RADII_M) -> pd.DataFrame:
    """One row per school: identity, I1 and I2 for each radius. `schools` needs row and col."""
    keep = ["school_id", "source_id", "name_ar", "name_en", "authority_inferred", "directorate", "row", "col"]
    base = schools[[c for c in keep if c in schools.columns]].reset_index(drop=True)
    parts = [base, pd.DataFrame({"run": [run] * len(base)}),
             i1_values(base["row"], base["col"], R, S, Q, F)]
    parts += [neighbourhood_stats(Q, base["row"], base["col"], radius) for radius in radii]
    return pd.concat(parts, axis=1)
