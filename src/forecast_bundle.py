"""One check that a rainfall raster R and a runoff raster Q belong together (finding F01, 15 Dec).

Why this module exists
----------------------
A forecast "bundle" is R (forecast rain of one local day) + Q (runoff computed from exactly that R)
+ their `.json` metadata. If R of one day were paired with Q of another day, every school value
would silently mix two forecasts. The MCP server (`mcp_server.data`), the school screening
(`src.schools.screening_for_run`) and the automatic refresh (Step 8.2) must therefore use the SAME
check, so this file is the only place where the rule is written.

The rule (no science is changed here; it only refuses inconsistent files):
1. Both rasters lie exactly on the master grid (size, transform, CRS; `src.grid`, T8). A raster in
   another real CRS is refused, not relabelled (F10.6).
2. Forecast bundle (`wb_R_*` / `wb_Q_*`):
   - both `.json` metadata files exist and can be read;
   - Q's `R_source` names the R file (Q was computed from this R);
   - both name the same local forecast day `window_local_date` (T11);
   - every provenance field written in BOTH files is equal: run id, model, model run time
     (`init_utc`), UTC window start / end, window hours, timezone.
   Nothing missing is reconstructed from other sources (e.g. from the forecast pointer).
3. Scenario bundle (`TEST_wb_R_<x>` / `TEST_wb_Q_<x>`, hypothetical uniform rain): the two names
   carry the same scenario `<x>`; if Q records `R_source`, it must name the R file.

`validate_bundle` returns what it checked, plus a file identity (path, modification time in ns,
size) that callers use as a cache key, so a rewritten file is never served from an old cache.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from src.grid import assert_on_master_grid, raster_profile

PROVENANCE_KEYS = ("run_id", "model", "init_utc", "window_local_date", "window_start_utc",
                   "window_end_utc", "window_hours", "timezone")


class BundleError(ValueError):
    """R and Q do not form one consistent forecast or scenario."""


def file_identity(path) -> tuple:
    """(absolute path, modification time in ns, size in bytes): changes when the file is rewritten."""
    p = Path(path).resolve()
    st = os.stat(p)
    return (str(p), st.st_mtime_ns, st.st_size)


def read_sidecar(raster_path, required: bool) -> dict | None:
    """The `.json` next to a raster. Missing -> None (or BundleError if required); unreadable -> BundleError."""
    j = Path(raster_path).with_suffix(".json")
    if not j.exists():
        if required:
            raise BundleError(f"metadata file missing: {j.name}")
        return None
    try:
        meta = json.loads(j.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BundleError(f"metadata file unreadable: {j.name} ({exc})") from None
    if not isinstance(meta, dict):
        raise BundleError(f"metadata file is not a JSON object: {j.name}")
    return meta


def bundle_kind(r_path, q_path) -> str:
    """'scenario' for TEST_wb_R_<x> / TEST_wb_Q_<x>, 'forecast' for wb_R_<x> / wb_Q_<x>."""
    r, q = Path(r_path).name, Path(q_path).name
    if r.startswith("TEST_wb_R_") and q.startswith("TEST_wb_Q_"):
        return "scenario"
    if r.startswith("TEST_") or q.startswith("TEST_"):
        raise BundleError(f"a scenario raster cannot be paired with a forecast raster: {r} / {q}")
    return "forecast"


def validate_bundle(r_path, q_path) -> dict:
    """Check that R and Q belong together (rules in the module docstring). Raises BundleError."""
    r_path, q_path = Path(r_path), Path(q_path)
    for p in (r_path, q_path):
        if not p.exists():
            raise BundleError(f"raster missing: {p.name}")
    for p in (r_path, q_path):
        try:
            assert_on_master_grid(raster_profile(p))
        except ValueError as exc:
            raise BundleError(f"{p.name}: {exc}") from None
    kind = bundle_kind(r_path, q_path)
    r_meta = read_sidecar(r_path, required=(kind == "forecast"))
    q_meta = read_sidecar(q_path, required=(kind == "forecast"))
    if kind == "scenario":
        if r_path.stem[len("TEST_wb_R_"):] != q_path.stem[len("TEST_wb_Q_"):]:
            raise BundleError(f"scenario names differ: {r_path.name} / {q_path.name}")
        if q_meta and q_meta.get("R_source") and q_meta["R_source"] != r_path.name:
            raise BundleError(f"Q was made from {q_meta['R_source']}, not {r_path.name}")
        day = None
    else:
        if not q_meta.get("R_source"):
            raise BundleError(f"{q_path.name}: metadata does not record its rain raster (R_source)")
        if q_meta["R_source"] != r_path.name:
            raise BundleError(f"Q was made from {q_meta['R_source']}, not {r_path.name}")
        day_r, day_q = r_meta.get("window_local_date"), q_meta.get("window_local_date")
        if not day_r or not day_q:
            raise BundleError("forecast metadata must give the local forecast day (window_local_date) in R and Q")
        for k in PROVENANCE_KEYS:
            if k in r_meta and k in q_meta and str(r_meta[k]) != str(q_meta[k]):
                raise BundleError(f"R and Q disagree on {k}: {r_meta[k]!r} vs {q_meta[k]!r}")
        day = day_r
    return {"kind": kind, "window_local_date": day,
            "run_id": (r_meta or {}).get("run_id"), "init_utc": (r_meta or {}).get("init_utc"),
            "model": (r_meta or {}).get("model"), "r_meta": r_meta or {}, "q_meta": q_meta or {},
            "identity": (file_identity(r_path), file_identity(q_path))}
