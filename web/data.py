"""Data for the website: every 100 m cell of Nablus Governorate for the 3D map, and the latest forecast.

Everything here is read from the same files and functions as the MCP server (mcp_server.data) and the
screening code (src.schools), so the website shows the same numbers as the assistant.

- map_data():      S (retention) and FHI class of every cell in a window around the governorate, the 323
                   schools with their two rain thresholds, and a few place labels.
- forecast_data(): the newest forecast run on disk: rain in the same window, and the runoff status of
                   every school from src.schools.screening_table (T13).

School thresholds (from the SCS-CN rule Q > 0 only when R > Ia, Ia = 0.2 S, config.IA_RATIO):
- ia   rain at which runoff starts in the school's own cell -> "runoff_at_school" (uniform rain)
- ian  smallest Ia among the valid cells of the 500 m neighbourhood -> "runoff_nearby" (uniform rain)
tests/test_web.py checks that these thresholds give the same status as screening_table.
"""
from __future__ import annotations

import base64
import threading
from functools import lru_cache

import numpy as np
import pandas as pd
from rasterio.features import geometry_mask

from mcp_server import data as D
from src import config
from src.schools import screening_table, window_offsets

STATUS_CODE = {"no_modelled_runoff": 0, "runoff_nearby": 1, "runoff_at_school": 2, "insufficient_data": -1}
LABEL_IDS = ["gn:282615", "loc:151185", "loc:151215"]      # Nablus city, Huwwara, Beita (always labelled)
N_LABELS = 12
_LOCK = threading.Lock()


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


@lru_cache(maxsize=1)
def window() -> dict:
    """Cells of Nablus Governorate (COD-AB ADM2 polygon) and the window around them, on the master grid."""
    g = D.static_grids()
    gov = D.governorates()
    poly = gov.loc[gov.adm2_pcode == config.NABLUS_ADM2_PCODE, "geometry"].iloc[0]
    transform = g["S_profile"]["transform"]
    inside = ~geometry_mask([poly], out_shape=g["S"].shape, transform=transform)
    rows, cols = np.where(inside)
    r0, r1, c0, c1 = int(rows.min()) - 2, int(rows.max()) + 3, int(cols.min()) - 2, int(cols.max()) + 3
    S = g["S"][r0:r1, c0:c1]
    cells = inside[r0:r1, c0:c1] & np.isfinite(S)
    return {"r0": r0, "c0": c0, "H": r1 - r0, "W": c1 - c0, "cells": cells, "transform": transform}


@lru_cache(maxsize=1)
def map_data() -> dict:
    g, w = D.static_grids(), window()
    r0, c0, H, W, cells = w["r0"], w["c0"], w["H"], w["W"], w["cells"]
    S = g["S"][r0:r0 + H, c0:c0 + W]
    K = g["FHI_class"][r0:r0 + H, c0:c0 + W]
    s10 = np.where(cells, np.round(np.nan_to_num(S) * 10), 65535).astype("<u2")
    k8 = np.where(cells, np.clip(np.nan_to_num(K), 0, 5), 0).astype("u1")
    Ia = config.IA_RATIO * g["S"]
    F = g["FHI"]
    dr, dc = window_offsets(500)
    out = []
    for _, s in D.schools().iterrows():
        r, c = int(s.row), int(s.col)
        rr, cc = r + dr, c + dc
        ok = (rr >= 0) & (rr < Ia.shape[0]) & (cc >= 0) & (cc < Ia.shape[1])
        near = Ia[rr[ok], cc[ok]]
        near = near[np.isfinite(near)]
        fhi = float(F[r, c]) if np.isfinite(F[r, c]) else None
        out.append({"id": s.school_id, "ar": _text(s.name_ar), "en": _text(s.name_en), "locality": _text(s.locality_name),
                    "r": r - r0, "c": c - c0,
                    "ia": round(float(Ia[r, c]), 1) if np.isfinite(Ia[r, c]) else None,
                    "ian": round(float(near.min()), 1) if near.size else None,
                    "fhi": None if fhi is None else round(fhi, 2), "k": int(g["FHI_class"][r, c])})
    return {"W": W, "H": H, "cell_m": 100, "n_cells": int(cells.sum()), "S10": _b64(s10), "cls": _b64(k8),
            "schools": out, "labels": _labels(w), "ia_ratio": config.IA_RATIO,
            "sources": ["S and FHI: Shadeed et al. (2019)", "Schools: Ministry of Education (2015)",
                        "Boundary: COD-AB", "Place names: GeoNames, PCBS"]}


def _text(v) -> str | None:
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)


def _labels(w: dict) -> list[dict]:
    gz = pd.read_csv(config.GAZETTEER_PATH)
    inv = ~w["transform"]
    loc = gz[(gz.kind == "locality") & gz.in_nablus_governorate.astype(bool) & gz.population.notna()]
    pick = pd.concat([gz[gz.place_id.isin(LABEL_IDS)], loc.sort_values("population", ascending=False)])
    out, seen = [], set()
    for _, p in pick.iterrows():
        if p.name_en in seen or len(out) >= N_LABELS:
            continue
        seen.add(p.name_en)
        c, r = inv @ (p.x, p.y)
        out.append({"ar": p.name_ar, "en": p.name_en, "r": round(r - w["r0"], 1), "c": round(c - w["c0"], 1)})
    return out


def latest_run():
    """Newest forecast run on disk (by forecast day, then model run), or None."""
    runs = D.available_runs()["runs"]
    return runs[-1] if runs else None


def forecast_data() -> dict:
    """Rain of the newest run in the map window, and the status of every school (src.schools.screening_table)."""
    found = latest_run()
    if found is None:
        return {"ok": False, "text_ar": "لا يوجد توقع مطر على هذا الجهاز بعد.", "text_en": "No rain forecast on this computer yet."}
    run, fresh = found
    with _LOCK:
        R, Q = D.run_grids(run)
        g, w = D.static_grids(), window()
        schools = D.schools()
        t = screening_table(schools, R, g["S"], Q, g["FHI"], run=run.run_id, window_local_date=run.window_local_date)
    r0, c0, H, W, cells = w["r0"], w["c0"], w["H"], w["W"], w["cells"]
    Rw = R[r0:r0 + H, c0:c0 + W]
    vals = Rw[cells & np.isfinite(Rw)]
    r10 = np.where(cells & np.isfinite(Rw), np.round(np.clip(np.nan_to_num(Rw), 0, 6000) * 10), 65535).astype("<u2")
    status = {sid: STATUS_CODE.get(st, -1) for sid, st in zip(t.school_id, t.runoff_status)}
    counts = {k: int(sum(1 for v in status.values() if v == code)) for k, code in
              (("at_school", 2), ("nearby", 1), ("dry", 0), ("no_data", -1))}
    ia = [s["ia"] for s in map_data()["schools"] if s["ia"] is not None]
    summary = D.run_summary(run, fresh)
    return {"ok": True, **summary, "rain_min": round(float(vals.min()), 1) if vals.size else None,
            "rain_max": round(float(vals.max()), 1) if vals.size else None,
            "lowest_threshold": round(min(ia), 1), "counts": counts, "status": status, "R10": _b64(r10)}
