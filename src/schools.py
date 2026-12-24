"""School indicators I1 and I2 and the screening table.

Decisions (docs/SCIENTIFIC_DECISIONS.md): T3 (I1, I2), T5 (NoData is never filled), T10 (FHI and runoff side by side,
no invented score or class), T12 (Ia is reported with R and Q), A3 (I2 window), A4 (I2 coverage),
A7 (a school is its MoE point).

- I1 = the values of the school's own 100 m master-grid cell: R, S, Ia, Q, FHI value and class.
- I2 = runoff generated within 250 m and 500 m: the cells whose CENTRE lies within the radius of
  the school cell's centre (A3), i.e. 21 and 81 cells. Wording: "runoff generated within X m",
  never "runoff reaching the school": nothing is routed.
- Coverage (A4): >= 80 % valid cells -> "ok"; 50-80 % -> "partial"; < 50 % -> "insufficient",
  and then no statistics are reported. Cells outside the grid count as not valid.
  Column names `coverage_250` / `coverage_500` (renamed from `status_<r>` on 14 Dec so they are
  not confused with `runoff_status`).
- `runoff_status` (T13): the factual forecast runoff status from `src.screening.runoff_status`.
- `window_local_date` (T11): the local forecast day of the run; empty for TEST scenarios.

The column names and order are frozen in SCREENING_COLUMNS (final schema, agreed 12 Dec,
implemented 14 Dec). `screening_for_run` builds the table for any R/Q pair on the master grid,
so a new forecast needs no code change.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src import config
from src.fhi import classify_fhi, fhi_label
from src.grid import assert_on_master_grid, read_raster
from src.runoff import initial_abstraction
from src.screening import runoff_status

IDENTITY_COLUMNS = ["school_id", "source_id", "name_ar", "name_en", "authority_inferred", "directorate",
                    "row", "col"]
RUN_COLUMNS = ["run", "window_local_date"]
I1_COLUMNS = ["R_mm", "S_mm", "Ia_mm", "Q_mm", "fhi", "fhi_class", "fhi_class_label", "data_status"]
I2_STATS = ["Q_mean", "Q_max", "pct_runoff", "n_valid", "pct_valid", "coverage"]
SCREENING_COLUMNS = (IDENTITY_COLUMNS + RUN_COLUMNS + I1_COLUMNS
                     + [f"{c}_{r}" for r in config.I2_RADII_M for c in I2_STATS] + ["runoff_status"])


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
    coverage        A4 coverage status; the three statistics are NaN when it is 'insufficient'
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
                         f"n_valid_{k}": n_valid, f"pct_valid_{k}": pct_valid.round(1), f"coverage_{k}": status})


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


def screening_table(schools: pd.DataFrame, R, S, Q, F, run: str, window_local_date: str | None = None,
                    radii=config.I2_RADII_M) -> pd.DataFrame:
    """One row per school, columns in the order of SCREENING_COLUMNS. `schools` needs row and col.

    `window_local_date` is the local forecast day (T11, "YYYY-MM-DD"); leave it None for scenarios.
    """
    if 500 not in radii:
        raise ValueError("runoff_status (T13) needs the 500 m neighbourhood")
    base = schools[[c for c in IDENTITY_COLUMNS if c in schools.columns]].reset_index(drop=True)
    parts = [base, pd.DataFrame({"run": [run] * len(base), "window_local_date": [window_local_date or ""] * len(base)}),
             i1_values(base["row"], base["col"], R, S, Q, F)]
    parts += [neighbourhood_stats(Q, base["row"], base["col"], radius) for radius in radii]
    t = pd.concat(parts, axis=1)
    t["runoff_status"] = [runoff_status(q, p, c) for q, p, c in
                          zip(t["Q_mm"], t["pct_runoff_500"], t["coverage_500"])]
    if tuple(radii) == tuple(config.I2_RADII_M):
        missing = [c for c in SCREENING_COLUMNS if c not in t.columns]
        if missing:
            raise ValueError(f"schools layer lacks columns {missing}")
        t = t[SCREENING_COLUMNS]
    return t


def run_name(q_path) -> str:
    """Run name from a runoff raster file name: wb_Q_<run>.tif -> <run>; TEST_wb_Q_<x>.tif -> TEST_<x>."""
    stem = Path(q_path).stem
    if stem.startswith("TEST_wb_Q_"):
        return "TEST_" + stem[len("TEST_wb_Q_"):]
    if stem.startswith("wb_Q_"):
        return stem[len("wb_Q_"):]
    raise ValueError(f"not a runoff raster name: {Path(q_path).name}")


def _sidecar(path) -> dict:
    j = Path(path).with_suffix(".json")
    return json.loads(j.read_text(encoding="utf-8")) if j.exists() else {}


def screening_for_run(r_path, q_path, schools: pd.DataFrame | None = None, S=None, F=None) -> pd.DataFrame:
    """Screening table for one R/Q pair (forecast or scenario), read from files.

    Checks that both rasters are on the master grid and belong together with the shared
    `src.forecast_bundle.validate_bundle` (15 Dec: the same check as the MCP server
    and the automatic refresh; raises `BundleError`, a ValueError). `window_local_date` comes from the checked
    metadata; it is empty for scenarios. S and F are read from config paths unless given (pass them
    when looping).
    """
    import geopandas as gpd

    from src.forecast_bundle import validate_bundle

    bundle = validate_bundle(r_path, q_path)
    if schools is None:
        schools = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer="schools")
    grids = {}
    for name, path in (("R", r_path), ("Q", q_path)):
        values, prof = read_raster(path)
        assert_on_master_grid(prof)
        grids[name] = values
    if S is None or F is None:
        S_, F_ = (read_raster(config.S_PATH)[0], read_raster(config.FHI_PATH)[0])
        S = S_ if S is None else S
        F = F_ if F is None else F
    return screening_table(schools, grids["R"], S, grids["Q"], F, run_name(q_path), bundle["window_local_date"])


def write_screening(table: pd.DataFrame, geometry, run: str | None = None,
                    csv_dir=None, gpkg_dir=None) -> tuple[Path, Path]:
    """Write results/school_screening_nablus_<run>.csv and data/processed/..._<run>.gpkg (layer screening).

    `csv_dir` / `gpkg_dir` (optional, added 15 Dec for the automatic refresh) write the same files
    into another folder (a staging folder that is published afterwards). Default: the folders above.
    """
    import geopandas as gpd

    run = run or table["run"].iloc[0]
    csv = Path(csv_dir or config.RESULTS) / f"school_screening_nablus_{run}.csv"
    gpkg = Path(gpkg_dir or config.DATA_PROCESSED) / f"school_screening_nablus_{run}.gpkg"
    table.to_csv(csv, index=False, encoding="utf-8-sig")
    gpd.GeoDataFrame(table, geometry=geometry, crs=config.CRS).to_file(gpkg, driver="GPKG", layer="screening")
    return csv, gpkg
