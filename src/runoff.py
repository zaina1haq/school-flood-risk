"""SCS-CN direct runoff (team decision T4).

Dr. Shadeed's equation, cell by cell, each cell with its own S (never an average S):

    Ia = 0.2 * S
    Q  = (R - Ia)^2 / (R + 0.8 * S)   if R > Ia
    Q  = 0                            otherwise

R = storm rainfall (mm), S = potential maximum retention (mm), Q = direct runoff (mm).
This matches his ArcGIS expression Con(R > 0.2*S, (R - 0.2*S)**2 / (R + 0.8*S), 0).

NoData rule (T5): if R or S is NaN, Q is NaN - never 0, never filled.
"""
from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import rasterio

from src import config
from src.grid import assert_on_master_grid, master_profile


def scs_runoff(R, S) -> np.ndarray:
    """Direct runoff Q (mm) from rainfall R (mm) and retention S (mm).

    Works on single numbers and on whole arrays (they broadcast).
    NaN in R or S gives NaN in Q. Negative R or S is a data error and raises ValueError.
    """
    R = np.asarray(R, dtype="float64")     # float, never uint16 (S is stored as uint16)
    S = np.asarray(S, dtype="float64")
    if np.any(R < 0) or np.any(S < 0):     # NaN compares False, so NaN passes through
        raise ValueError("rainfall R and retention S must be >= 0 mm")
    Ia = config.IA_RATIO * S               # initial abstraction: rain absorbed before runoff starts
    with np.errstate(invalid="ignore", divide="ignore"):
        Q = np.where(R > Ia, (R - Ia) ** 2 / (R + (1 - config.IA_RATIO) * S), 0.0)
    return np.where(np.isnan(R) | np.isnan(S), np.nan, Q)


def runoff_raster(R, r_profile: dict, S, s_profile: dict) -> np.ndarray:
    """Q for whole rasters, after checking that R and S both sit on the master grid."""
    assert_on_master_grid(r_profile)
    assert_on_master_grid(s_profile)
    R = np.asarray(R)
    S = np.asarray(S)
    if R.shape != S.shape:
        raise ValueError(f"R shape {R.shape} != S shape {S.shape}")
    return scs_runoff(R, S)


def uniform_rain(mm: float) -> np.ndarray:
    """A rainfall raster with the same value on every cell of the master grid (demo scenarios)."""
    return np.full((config.GRID_HEIGHT, config.GRID_WIDTH), float(mm), dtype="float64")


def _git_commit() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.ROOT,
                             capture_output=True, text=True, timeout=10,
                             # git is a console program: without this, the scheduled pythonw refresh opens a terminal
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return out.stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def write_raster(path, values, tags: dict | None = None) -> dict:
    """Write a float32 raster on the master grid, with run metadata.

    The metadata is stored twice: as GeoTIFF tags (visible in QGIS > Properties >
    Metadata) and in a JSON file next to the raster (same name, .json), so every
    output records what produced it. Returns the metadata dict.
    """
    values = np.asarray(values, dtype="float32")
    if values.shape != (config.GRID_HEIGHT, config.GRID_WIDTH):
        raise ValueError(f"shape {values.shape} is not the master grid "
                         f"({config.GRID_HEIGHT}, {config.GRID_WIDTH})")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit": _git_commit(),
        "crs": config.CRS,
        "units": "mm",
        **{k: v for k, v in (tags or {}).items()},
    }
    with rasterio.open(path, "w", **master_profile()) as dst:
        dst.write(values, 1)
        dst.update_tags(**{k: json.dumps(v) if not isinstance(v, str) else v
                           for k, v in meta.items()})
    path.with_suffix(".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta


def initial_abstraction(S) -> np.ndarray:
    """Ia = 0.2 * S (mm): rain absorbed before runoff starts. NaN stays NaN."""
    return config.IA_RATIO * np.asarray(S, dtype="float64")


def run_uniform(mm: float, S, s_profile: dict) -> np.ndarray:
    """Q for the same rainfall `mm` on every cell (demo scenarios: a dry forecast gives Q = 0)."""
    return runoff_raster(uniform_rain(mm), master_profile(), S, s_profile)


def runoff_summary(R, S, Q, mask=None) -> dict:
    """Plain-number summary of one runoff result over the valid cells (optionally inside `mask`).

    volume: 1 mm of runoff on one 100 m x 100 m cell = 10 m3.
    Ia = 0.2 S is the rain a cell absorbs before any runoff starts (T12: reported with R and Q).
    `max_R_minus_Ia_mm` < 0 means no cell produces runoff; its size is how far the forecast
    rain stays below Ia even at the cell closest to producing runoff.
    """
    valid = np.isfinite(Q) & np.isfinite(R) & np.isfinite(S)
    if mask is not None:
        valid &= mask
    r, q, s = R[valid], Q[valid], S[valid]
    wet = q > 0
    cell_m2 = config.CELL_SIZE ** 2
    return {
        "valid_cells": int(valid.sum()),
        "cells_with_runoff": int(wet.sum()),
        "pct_cells_with_runoff": round(100 * float(wet.mean()), 1) if valid.any() else float("nan"),
        "cells_rain_above_Ia": int((r > config.IA_RATIO * s).sum()),
        "min_Ia_mm": round(float((config.IA_RATIO * s).min()), 2),
        "max_R_minus_Ia_mm": round(float((r - config.IA_RATIO * s).max()), 2),
        "mean_R_mm": round(float(r.mean()), 2),
        "max_R_mm": round(float(r.max()), 2),
        "mean_Q_mm": round(float(q.mean()), 2),
        "max_Q_mm": round(float(q.max()), 2),
        "runoff_volume_m3": round(float(q.sum()) / 1000 * cell_m2),
        "runoff_ratio": round(float(q.sum() / r.sum()), 3) if r.sum() > 0 else 0.0,
    }
