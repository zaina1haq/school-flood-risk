"""ECMWF IFS forecast rainfall on the master grid (Steps 3.1-3.4; decisions T7, T8, A1, A6).

Workflow
1. `request_lattice(S)`: points every ~3 km over the West Bank (A6), converted to WGS84.
2. `fetch_run(...)`: find the latest ECMWF IFS run (`model_run_info`, `choose_run`), then
   download its hourly precipitation from the Open-Meteo **Single Runs API** with `run=<init>`,
   so every batch comes from the SAME model run (never `best_match`, never a stitched series).
   ARCHIVE every raw answer plus a manifest (run, request time, window, parameters). Needs internet.
3. `build_rain(run_dir, S)`: rebuild everything from the archive only (offline):
   de-duplicate the returned model grid points, sum the window, give every valid cell the
   value of its nearest model grid point, write the R raster, the point-ID raster and a
   points table. Running it twice on the same archive gives identical rasters.

Honest limitation: the model grid is ~9 km. Copying a 9 km value onto 100 m cells does not
create 100 m rainfall information; it only lets each cell be combined with its own S.

Forecast window (team decision T11, replaces A1): TOMORROW's local calendar day in Palestine
(`Asia/Hebron`), from 00:00 to the following midnight. The local midnights are converted to UTC
with the official time-zone rules, so the window is 24 h on normal days, 23 h on the spring
daylight-saving day and 25 h on the autumn one (e.g. 28 Mar 2026 = 23 h, 24 Oct 2026 = 25 h).
The whole window lies after the download time, so R is a forecast, not observations.

Time convention: Open-Meteo `precipitation` is the sum over the PRECEDING hour, so the value
stamped T covers (T-1h, T]. A window (start, end] therefore uses the stamps start+1h ... end.
Example (winter, UTC+2): local day 12 Dec = 11 Dec 22:00 UTC -> 12 Dec 22:00 UTC, which uses the
24 stamps 11 Dec 23:00 ... 12 Dec 22:00 UTC.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
from pyproj import Transformer
from scipy.spatial import cKDTree

from src import config
from src.grid import cell_center
from src.runoff import write_raster

_TO_WGS84 = Transformer.from_crs(config.CRS, "EPSG:4326", always_xy=True)
_FROM_WGS84 = Transformer.from_crs("EPSG:4326", config.CRS, always_xy=True)
_TIME_FMT = "%Y-%m-%dT%H:%MZ"
LOCAL_TZ = ZoneInfo(config.RAIN_TIMEZONE)


def _utc(ts) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc)


def _fmt(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime(_TIME_FMT)


def _parse(s: str) -> datetime:
    return datetime.strptime(s, _TIME_FMT).replace(tzinfo=timezone.utc)


# --- 1. Request lattice --------------------------------------------------------

def valid_cell_centres(S):
    """x, y (EPSG:28191) and row, col of every cell with a valid S value."""
    rows, cols = np.nonzero(np.isfinite(S))
    x, y = cell_center(rows, cols)
    return x, y, rows, cols


def request_lattice(S, spacing=config.RAIN_LATTICE_M, margin=config.RAIN_LATTICE_MARGIN_M):
    """Lattice points (EPSG:28191 and WGS84) within `margin` of a valid S cell.

    Returns a DataFrame with columns x, y, lon, lat.
    """
    x, y, _, _ = valid_cell_centres(S)
    gx = np.arange(x.min() - margin, x.max() + margin + spacing, spacing)
    gy = np.arange(y.min() - margin, y.max() + margin + spacing, spacing)
    X, Y = (a.ravel() for a in np.meshgrid(gx, gy))
    dist, _ = cKDTree(np.column_stack([x, y])).query(np.column_stack([X, Y]))
    keep = dist <= margin
    lon, lat = _TO_WGS84.transform(X[keep], Y[keep])
    return pd.DataFrame({"x": X[keep], "y": Y[keep], "lon": np.round(lon, 4), "lat": np.round(lat, 4)})


# --- 2. Download + archive (online) -------------------------------------------

def _get_json(session, url, params=None, tries=4, sleep=time.sleep):
    """GET with retries. 429 (rate limit) waits a minute; other errors back off 5/15/45 s."""
    for attempt in range(tries):
        try:
            r = session.get(url, params=params, timeout=60)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 429:
                wait = 60
            elif r.status_code >= 500:
                wait = 5 * 3 ** attempt
            else:   # 4xx other than 429: our request is wrong, retrying will not help
                raise RuntimeError(f"Open-Meteo {r.status_code}: {r.text[:300]}")
        except (requests.ConnectionError, requests.Timeout):
            wait = 5 * 3 ** attempt
        if attempt < tries - 1:
            sleep(wait)
    raise RuntimeError(f"Open-Meteo unavailable after {tries} tries: {url}")


def model_run_info(session=None, sleep=time.sleep) -> dict:
    """Latest ECMWF IFS run on Open-Meteo.

    Read from the model's meta.json: the same file the official "Model Updates" page
    (https://open-meteo.com/en/docs/model-updates) loads to show each model's update times.
    """
    meta = _get_json(session or requests.Session(), config.RAIN_META_URL, sleep=sleep)
    return {"init_utc": _fmt(_utc(meta["last_run_initialisation_time"])),
            "available_utc": _fmt(_utc(meta["last_run_availability_time"])),
            "update_interval_h": int(meta.get("update_interval_seconds", 21600)) // 3600,
            "raw": meta}


def choose_run(info: dict, now: datetime) -> datetime:
    """The run to download: the latest one, unless it became available less than 10 minutes
    ago (Open-Meteo advises waiting 10 min); then the run before it."""
    init = _parse(info["init_utc"])
    fresh = now - _parse(info["available_utc"]) < timedelta(minutes=config.RAIN_AVAILABILITY_WAIT_MIN)
    return init - timedelta(hours=info["update_interval_h"]) if fresh else init


def tomorrow_local(request_time: datetime) -> date:
    """Tomorrow's date in Palestine (Asia/Hebron) at the moment of the request."""
    return request_time.astimezone(LOCAL_TZ).date() + timedelta(days=1)


def local_day_window(day: date, tz=None) -> tuple[datetime, datetime]:
    """(start, end] in UTC of the local calendar day `day`: local 00:00 to the next local 00:00.

    The official tz rules give 23 h or 25 h on daylight-saving change days. `tz` defaults to the
    project time zone (Asia/Hebron); `src.forecast_bundle` passes the zone a bundle declares (AUD3-F01).
    """
    tz = tz or LOCAL_TZ
    midnight = datetime.min.time()
    start = datetime.combine(day, midnight, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day + timedelta(days=1), midnight, tzinfo=tz).astimezone(timezone.utc)
    return start, end


def forecast_freshness(meta: dict, now: datetime | None = None) -> dict:
    """Is a forecast (manifest or raster .json) still 'tomorrow's forecast' at time `now`?

    Compares its `window_local_date` with today in Asia/Hebron. Only `tomorrow` is current;
    `today` = the day has started (partly observed), `past` = archived example, `later` = a
    day after tomorrow. Answers must say which one they use; an archived forecast is never
    presented as current.
    """
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(LOCAL_TZ).date()
    if not meta.get("window_local_date"):
        return {"window_local_date": None, "today_local": today.isoformat(), "status": "unknown",
                "is_current": False, "label": "forecast window has no local date (older run format)"}
    day = date.fromisoformat(meta["window_local_date"])
    offset = (day - today).days
    status = {1: "tomorrow", 0: "today"}.get(offset, "past" if offset < 0 else "later")
    label = {"tomorrow": f"current forecast for tomorrow ({day})",
             "today": f"forecast for today ({day}), issued before the day started",
             "past": f"ARCHIVED forecast for {day} (not current)",
             "later": f"forecast for {day}, after tomorrow"}[status]
    return {"window_local_date": day.isoformat(), "today_local": today.isoformat(), "status": status,
            "is_current": status == "tomorrow", "label": label}


def fetch_run(lattice: pd.DataFrame, day: date | None = None, archive=config.RAIN_ARCHIVE,
              session=None, sleep=time.sleep, now=None) -> Path:
    """Download one pinned model run for all lattice points and archive it. Returns the run folder.

    `day` = local calendar day to forecast (default: tomorrow in Asia/Hebron). The whole day
    must lie after the download time (a forecast) and within the run's hourly range (+90 h).
    """
    session = session or requests.Session()
    info = model_run_info(session)
    request_time = now or datetime.now(timezone.utc)
    init = choose_run(info, request_time)
    day = day or tomorrow_local(request_time)
    start, end = local_day_window(day)
    if start < request_time:
        raise ValueError(f"local day {day} has already started ({_fmt(start)}); only future days are forecasts")
    if end - init > timedelta(hours=config.RAIN_MAX_LEAD_H):
        raise ValueError(f"local day {day} ends more than {config.RAIN_MAX_LEAD_H} h after the run {init}")
    hours = int((end - start) / timedelta(hours=1))
    run_id = f"{config.RAIN_MODEL}_{init:%Y%m%d%H}_req{request_time:%Y%m%dT%H%M}Z"
    run_dir = Path(archive) / run_id
    if (run_dir / "manifest.json").exists():
        raise FileExistsError(f"{run_dir} already exists; archived runs are never overwritten")
    (run_dir / "raw").mkdir(parents=True, exist_ok=True)

    params = {"hourly": "precipitation", "models": config.RAIN_MODEL,
              "cell_selection": config.RAIN_CELL_SELECTION, "timezone": "GMT",
              "run": f"{init:%Y-%m-%dT%H:%M}"}         # pins every batch to this one run
    n = config.RAIN_BATCH_SIZE
    batches = [lattice.iloc[i:i + n] for i in range(0, len(lattice), n)]
    pause = 60.0 * n / config.RAIN_MAX_LOCATIONS_PER_MIN
    for k, b in enumerate(batches):
        p = {**params, "latitude": ",".join(f"{v:.4f}" for v in b.lat),
             "longitude": ",".join(f"{v:.4f}" for v in b.lon)}
        answer = _get_json(session, config.RAIN_SINGLE_RUN_URL, p, sleep=sleep)
        if isinstance(answer, dict):          # a single location returns an object, not a list
            answer = [answer]
        (run_dir / "raw" / f"batch_{k:03d}.json").write_text(json.dumps(
            {"request_lat": b.lat.tolist(), "request_lon": b.lon.tolist(), "response": answer}),
            encoding="utf-8")
        if k < len(batches) - 1:
            sleep(pause)

    manifest = {
        "run_id": run_id, "model": config.RAIN_MODEL, "init_utc": _fmt(init),
        "latest_run_on_server_utc": info["init_utc"], "latest_available_utc": info["available_utc"],
        "request_time_utc": _fmt(request_time),
        "window_local_date": day.isoformat(), "timezone": config.RAIN_TIMEZONE,
        "window_start_local": start.astimezone(LOCAL_TZ).isoformat(),
        "window_end_local": end.astimezone(LOCAL_TZ).isoformat(),
        "window_start_utc": _fmt(start), "window_end_utc": _fmt(end), "window_hours": hours,
        "window_rule": ("local calendar day 00:00 -> next 00:00 (Asia/Hebron), as (start, end] in UTC; "
                        "precipitation stamped T = sum over (T-1h, T], so stamps start+1h ... end are summed"),
        "api_url": config.RAIN_SINGLE_RUN_URL, "params": params,
        "lattice_m": config.RAIN_LATTICE_M, "lattice_margin_m": config.RAIN_LATTICE_MARGIN_M,
        "n_requested": int(len(lattice)), "n_batches": len(batches),
        "attribution": config.RAIN_ATTRIBUTION, "model_meta": info["raw"],
    }
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return run_dir


# --- 3. Rebuild from the archive (offline) -----------------------------------

def window_problem(times, values, start: datetime, end: datetime) -> str | None:
    """Why the hourly series cannot give the window total, or None if it can (finding F03, 15 Dec).

    The window (start, end] uses the stamps start+1h, start+2h, ..., end (precipitation stamped T
    is the total of the PRECEDING hour, T-1h..T). Because start and end are the UTC times of two
    local midnights, the expected list has 23, 24 or 25 stamps on daylight-saving days by itself.
    The series must contain EXACTLY these stamps, each once, with a finite value >= 0. Counting
    stamps is not enough: a duplicated stamp could hide a missing hour.
    """
    if len(times) != len(values):
        return "times and values differ in length"
    try:
        t = pd.to_datetime(pd.Series(list(times)), format="%Y-%m-%dT%H:%M")
    except (ValueError, TypeError):
        return "a time stamp cannot be read"
    if t.isna().any():
        return "a time stamp is missing"
    t = t.dt.tz_localize("UTC")
    if t.duplicated().any():
        return "duplicate time stamps"
    expected = pd.date_range(start + timedelta(hours=1), end, freq="h")
    sel = ((t > start) & (t <= end)).to_numpy()
    got = pd.DatetimeIndex(t[sel]).sort_values()
    if len(got) != len(expected) or not (got == expected).all():
        missing = len(expected.difference(got))
        extra = len(got.difference(expected))
        return f"window stamps differ from the expected hourly stamps ({missing} missing, {extra} unexpected)"
    v = pd.to_numeric(pd.Series(list(values), dtype="object"), errors="coerce").to_numpy(dtype="float64")[sel]
    if not np.isfinite(v).all():
        return "missing or non-numeric value in the window"
    if (v < 0).any():
        return "negative precipitation in the window"
    return None


def window_sum(times, values, start: datetime, end: datetime) -> float:
    """Sum of hourly values stamped in (start, end]. NaN unless the series passes `window_problem`."""
    if window_problem(times, values, start, end) is not None:
        return float("nan")
    t = pd.to_datetime(pd.Series(list(times)), format="%Y-%m-%dT%H:%M").dt.tz_localize("UTC")
    sel = ((t > start) & (t <= end)).to_numpy()
    v = pd.to_numeric(pd.Series(list(values), dtype="object"), errors="coerce").to_numpy(dtype="float64")
    return float(v[sel].sum())


def load_points(run_dir) -> tuple[pd.DataFrame, dict]:
    """Unique model grid points of an archived run, with their window rainfall R_mm.

    Several lattice points usually return the same model grid point; their series must be
    identical (checked) and the point is kept once. Every series must start at the run's
    initialisation time (checked): that proves each answer came from the pinned run.
    """
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    start, end = _parse(manifest["window_start_utc"]), _parse(manifest["window_end_utc"])
    first_stamp = manifest["init_utc"][:-1]           # "2026-12-11T06:00Z" -> "2026-12-11T06:00"
    seen: dict[tuple, dict] = {}
    for f in sorted((run_dir / "raw").glob("batch_*.json")):
        for loc in json.loads(f.read_text(encoding="utf-8"))["response"]:
            if loc["hourly"]["time"][0] != first_stamp:
                raise ValueError(f"{f.name}: series starts {loc['hourly']['time'][0]}, "
                                 f"not at the run time {first_stamp}")
            key = (round(loc["latitude"], 5), round(loc["longitude"], 5))
            series = loc["hourly"]["precipitation"]
            if key in seen:
                old = np.array(seen[key]["series"], dtype=float)
                if not np.array_equal(old, np.array(series, dtype=float), equal_nan=True):
                    raise ValueError(f"model point {key} returned two different series")
                seen[key]["n_requests"] += 1
                continue
            seen[key] = {"lat": key[0], "lon": key[1], "elevation_m": loc.get("elevation"),
                         "n_requests": 1, "series": series,
                         "R_mm": window_sum(loc["hourly"]["time"], series, start, end)}
    pts = pd.DataFrame(seen.values()).drop(columns="series")
    pts = pts.sort_values(["lat", "lon"], ascending=[False, True]).reset_index(drop=True)
    pts.insert(0, "point_id", np.arange(len(pts)))
    pts["x"], pts["y"] = _FROM_WGS84.transform(pts.lon.to_numpy(), pts.lat.to_numpy())
    return pts, manifest


def assign_nearest(points: pd.DataFrame, S):
    """For every valid S cell: the id of the nearest model point and the distance (m)."""
    x, y, rows, cols = valid_cell_centres(S)
    dist, idx = cKDTree(points[["x", "y"]].to_numpy()).query(np.column_stack([x, y]))
    ids = np.full(S.shape, np.nan)
    ids[rows, cols] = points.point_id.to_numpy()[idx]
    return ids, dist


def build_rain(run_dir, S, out_dir=config.RAIN_OUT, extra_tags: dict | None = None) -> dict:
    """Offline: archived run -> R raster, point-ID raster, points CSV, metadata.

    Refuses to overwrite an existing output that came from a DIFFERENT archived run
    (rebuilding the same run gives identical files, so that is allowed).
    `extra_tags` (15 Dec, AUD2-F05) adds provenance fields such as `bundle_schema` and `archive_run`
    to the metadata of R and of the point-ID raster; values and method are unchanged.
    """
    points, manifest = load_points(run_dir)
    ids, dist = assign_nearest(points, S)
    R = np.full(S.shape, np.nan)
    ok = np.isfinite(ids)
    R[ok] = points.R_mm.to_numpy()[ids[ok].astype(int)]

    init = _parse(manifest["init_utc"])
    wstart = _parse(manifest["window_start_utc"])
    if "window_local_date" in manifest:      # T11 runs: named after the forecast day
        stem = f"wb_R_{config.RAIN_MODEL}_{init:%Y%m%d%H}_for{manifest['window_local_date'].replace('-', '')}"
    else:                                     # older next-24-h runs keep their original names
        stem = f"wb_R_{config.RAIN_MODEL}_{init:%Y%m%d%H}_from{wstart:%Y%m%d%H}_{manifest['window_hours']}h"
    out_dir = Path(out_dir)
    old = out_dir / f"{stem}.json"
    if old.exists() and json.loads(old.read_text(encoding="utf-8")).get("run_id") != manifest["run_id"]:
        raise FileExistsError(f"{old.name} was built from another archived run; not overwritten")
    used = np.unique(ids[ok]).astype(int)
    vals = R[np.isfinite(R)]      # AUD2-F12: statistics only of valid cells (a partial download may leave none)
    tags = {"run_id": manifest["run_id"], "model": manifest["model"],
            "init_utc": manifest["init_utc"], "window_start_utc": manifest["window_start_utc"],
            "window_end_utc": manifest["window_end_utc"], "window_hours": manifest["window_hours"],
            **{k: manifest[k] for k in ("window_local_date", "timezone", "window_start_local",
                                        "window_end_local") if k in manifest},
            "attribution": manifest["attribution"], "S_source": config.S_PATH.name,
            "method": "nearest model grid point, values preserved (T8)", **(extra_tags or {})}
    summary = {"n_model_points": int(len(points)), "n_points_used": int(len(used)),
               "max_assign_distance_km": round(float(dist.max()) / 1000, 2),
               "R_min_mm": float(vals.min()) if vals.size else None,
               "R_mean_mm": round(float(vals.mean()), 3) if vals.size else None,
               "R_max_mm": float(vals.max()) if vals.size else None, "valid_cells": int(ok.sum()),
               "valid_rain_cells": int(vals.size),
               "points_with_missing_hours": int(points.R_mm.isna().sum())}
    write_raster(out_dir / f"{stem}.tif", R, {**tags, "variable": "R forecast rainfall", **summary})
    write_raster(out_dir / f"{stem}_pointid.tif", ids,
                 {**tags, "variable": "id of the model grid point (see _points.csv)", "units": "id"})
    points.to_csv(out_dir / f"{stem}_points.csv", index=False)
    return {"stem": stem, "out_dir": str(out_dir), **summary, "manifest": manifest}
