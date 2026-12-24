"""Data for the website: the 3D map and the forecast, from the same functions as the assistant's tools.

Nothing is calculated here that the MCP tools do not calculate the same way:

- map_data():      the 100 m cells of Nablus Governorate (S and FHI class from mcp_server.data.static_grids),
                   the 323 schools, and the wording of the tools (status and FHI class labels).
                   For a uniform rain scenario the page needs, per school, only the retention S of its cell
                   (`s`), the smallest S among the valid cells within 500 m (`sn`) and the 500 m coverage
                   (`cov`). With Ia = IA_RATIO * S the status rules of src.screening.runoff_status become:
                   R > Ia(s) -> runoff_at_school; coverage insufficient -> insufficient_data;
                   R > Ia(sn) -> runoff_nearby; otherwise no_modelled_runoff.
                   tests/test_web.py compares this with point_query.cell_report for every school.
                   Missing data is never shown as zero: a cell of the governorate without S is sent as
                   S_NODATA (65534; 65535 is outside the governorate), a cell without FHI has class 0 ("No data"
                   in FHI_CLASS_TEXT), and the page shows both as "Not enough data", like the tools.
- forecast_data(): mcp_server.data.rain_context("forecast"), the same call the tools make: tomorrow's
                   forecast only, never an archived one in its place. Status, R, Ia and Q of each school come
                   from point_query.cell_report; the map gets the published Q grid itself, where a cell without
                   Q is 65535 ("Not enough data"), never 0. With no forecast for tomorrow there is no result at all.

Runoff in the page (web/static/js/engines/model.js) is the same equation as src.runoff.scs_runoff, in the
same order of operations; tests/test_web.py runs both on the same numbers.
"""
from __future__ import annotations

import base64
import math
import threading
from functools import lru_cache

import numpy as np
import pandas as pd
from pyproj import Transformer
from rasterio.features import geometry_mask

from app.components import WARNINGS_AR
from mcp_server import data as D
from mcp_server.responses import mm_display, mm_value
from mcp_server.tools.point_query import FHI_CLASS_TEXT, STATUS_SHORT, cell_report
from src import config
from src.schools import neighbourhood_stats, window_offsets

LABEL_IDS = ["gn:282615", "loc:151185", "loc:151215"]      # Nablus city, Huwwara, Beita (always labelled)
N_LABELS = 12
NODATA16 = 65535          # outside the governorate (S) or no Q (forecast)
S_NODATA = 65534          # inside the governorate, S missing: "Not enough data", never 0
WARN_KEYS = ("partial_nodata", "neighbourhood_partial_coverage")
_LOCK = threading.Lock()


def _b64(a: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode()


def _text(v) -> str | None:
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)


def _num(v, nd=1):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else round(float(v), nd)


@lru_cache(maxsize=1)
def window() -> dict:
    """Cells of Nablus Governorate (COD-AB ADM2 polygon, cell centre inside) and the window around them."""
    g = D.static_grids()
    gov = D.governorates()
    poly = gov.loc[gov.adm2_pcode == config.NABLUS_ADM2_PCODE, "geometry"].iloc[0]
    transform = g["S_profile"]["transform"]
    inside = ~geometry_mask([poly], out_shape=g["S"].shape, transform=transform)
    rows, cols = np.where(inside)
    r0, r1, c0, c1 = int(rows.min()) - 2, int(rows.max()) + 3, int(cols.min()) - 2, int(cols.max()) + 3
    cells = inside[r0:r1, c0:c1]                                     # every cell of the governorate, with data or not
    return {"r0": r0, "c0": c0, "H": r1 - r0, "W": c1 - c0, "cells": cells, "transform": transform}


def labels() -> dict:
    """The tools' own wording, so the website says exactly what the assistant says (warnings: the Arabic
    interface's wording, app.components.WARNINGS_AR)."""
    return {"status": {k: {"en": v[0], "ar": v[1]} for k, v in STATUS_SHORT.items()},
            "fhi_class": {str(k): {"en": v[0], "ar": v[1]} for k, v in FHI_CLASS_TEXT.items()},
            "warn": {k: WARNINGS_AR[k] for k in WARN_KEYS}}


@lru_cache(maxsize=1)
def map_data() -> dict:
    g, w = D.static_grids(), window()
    r0, c0, H, W, cells = w["r0"], w["c0"], w["H"], w["W"], w["cells"]
    S = g["S"]
    Sw = S[r0:r0 + H, c0:c0 + W]
    K = g["FHI_class"][r0:r0 + H, c0:c0 + W]
    if np.any(np.isfinite(Sw) & (np.mod(Sw, 1) != 0)):
        raise ValueError("S is expected in whole millimetres (uint16 raster)")
    s16 = np.where(cells, np.where(np.isfinite(Sw), np.nan_to_num(Sw), S_NODATA), NODATA16).astype("<u2")  # whole mm
    Fw = g["FHI"][r0:r0 + H, c0:c0 + W]
    k8 = np.where(cells & np.isfinite(Fw), np.clip(K, 0, 5), 0).astype("u1")      # 0 = no FHI ("No data")
    sch = D.schools()
    rows, cols = sch.row.to_numpy(int), sch.col.to_numpy(int)
    cov = neighbourhood_stats(D.scenario_grids(0.0)[1], rows, cols, 500)["coverage_500"].tolist()
    dr, dc = window_offsets(500)
    at = sch.geometry.to_crs("EPSG:4326")                           # the school points themselves, for the street map
    out = []
    for i, s in enumerate(sch.itertuples()):
        r, c = rows[i], cols[i]
        rr, cc = r + dr, c + dc
        ok = (rr >= 0) & (rr < S.shape[0]) & (cc >= 0) & (cc < S.shape[1])
        near = S[rr[ok], cc[ok]]
        near = near[np.isfinite(near)]
        s_here = S[r, c]
        f = g["FHI"][r, c]
        out.append({"id": s.school_id, "ar": _text(s.name_ar), "en": _text(s.name_en), "locality": _text(s.locality_name),
                    "r": int(r - r0), "c": int(c - c0), "lat": round(at.iloc[i].y, 6), "lon": round(at.iloc[i].x, 6),
                    "s": None if not np.isfinite(s_here) else int(s_here),
                    "sn": int(near.min()) if near.size else None, "cov": cov[i],
                    "ia": _num(config.IA_RATIO * s_here) if np.isfinite(s_here) else None,
                    "fhi": _num(f, 2) if np.isfinite(f) else None,
                    "k": int(g["FHI_class"][r, c]) if np.isfinite(f) else 0})
    return {"W": W, "H": H, "cell_m": 100, "n_cells": int(cells.sum()), "S": _b64(s16), "cls": _b64(k8),
            "ia_ratio": config.IA_RATIO, "schools": out, "labels": _labels(w), "geo": _geo(w), "text": labels(),
            "sources": ["S and FHI: Shadeed (2019)", "Schools: Ministry of Education / UNICEF 2015 (HDX)",
                        "Boundary: OCHA COD-AB", "Place names: GeoNames, PCBS"]}


def _geo(w: dict) -> dict:
    """Where the grid lies on a web map (EPSG:3857): a cubic fit of x and y to u = column / W, v = row / H over the grid
    corners, from the project's own EPSG:28191 coordinates. The page needs no projection library; the fit is checked in tests."""
    r, c = np.mgrid[0:w["H"] + 1, 0:w["W"] + 1]
    x, y = w["transform"] @ (c.ravel() + w["c0"], r.ravel() + w["r0"])
    u, v = c.ravel() / w["W"], r.ravel() / w["H"]
    basis = np.stack([np.ones_like(u), u, v, u * u, u * v, v * v, u ** 3, u * u * v, u * v * v, v ** 3], axis=1)
    X, Y = Transformer.from_crs(config.CRS, "EPSG:3857", always_xy=True).transform(x, y)
    return {"x": np.linalg.lstsq(basis, np.asarray(X), rcond=None)[0].tolist(), "y": np.linalg.lstsq(basis, np.asarray(Y), rcond=None)[0].tolist()}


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


def forecast_data(now=None) -> dict:
    """Tomorrow's forecast exactly as the tools see it (mcp_server.data.rain_context), per school and per cell.
    `now` is only for tests (the same argument as rain_context)."""
    with _LOCK:
        ctx, err = D.rain_context("forecast", now=now)
        if err is not None:
            code, en, ar, details = err
            latest = (details or {}).get("latest_available")
            return {"ok": False, "code": code, "text_en": en, "text_ar": ar,
                    "latest_day": latest.get("forecast_day") if latest else None}
        sch = D.schools()
        rep = cell_report(sch.row.to_numpy(int), sch.col.to_numpy(int), ctx)
    w = window()
    r0, c0, H, W, cells = w["r0"], w["c0"], w["H"], w["W"], w["cells"]
    Qw, Rw = ctx.Q[r0:r0 + H, c0:c0 + W], ctx.R[r0:r0 + H, c0:c0 + W]
    valid = cells & np.isfinite(Qw)
    q100 = np.where(valid, np.minimum(np.ceil(np.nan_to_num(Qw) * 100), NODATA16 - 1), NODATA16).astype("<u2")
    rv = Rw[cells & np.isfinite(Rw)]
    schools = {}
    for s, x in zip(sch.school_id, rep):
        schools[s] = {"status": x["runoff_status"], "R": mm_value(x["R_mm"]), "Ia": mm_value(x["Ia_mm"]),
                      "Q": mm_value(x["Q_mm"]), "Q_en": mm_display(x["Q_mm"]), "Q_ar": mm_display(x["Q_mm"], "ar"),
                      "pct500": x["i2_500"]["pct_cells_with_runoff"], "cov": x["i2_500"]["coverage_status"],
                      "nodata": x["data_status"] != "ok"}
    counts = {k: sum(1 for v in schools.values() if v["status"] == k) for k in STATUS_SHORT}
    t = ctx.technical
    return {"ok": True, "run_id": t.get("run_id"), "forecast_day": ctx.simple.get("forecast_day"),
            "freshness_status": ctx.simple.get("freshness_status"), "is_tomorrow": ctx.simple.get("is_tomorrow"),
            "label_en": ctx.simple.get("label_en"), "label_ar": ctx.simple.get("label_ar"),
            "model_run_utc": t.get("model_run_utc"), "window_start_utc": t.get("window_start_utc"),
            "window_end_utc": t.get("window_end_utc"), "timezone": t.get("timezone"),
            "warnings": ctx.warnings, "limitations": ctx.limitations,
            "rain_min": _num(rv.min()) if rv.size else None, "rain_max": _num(rv.max()) if rv.size else None,
            "lowest_threshold": _num(min(config.IA_RATIO * x["s"] for x in map_data()["schools"] if x["s"] is not None)),
            "counts": counts, "schools": schools, "Q100": _b64(q100)}
