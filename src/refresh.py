"""Step 8.2: automatic refresh of tomorrow's forecast (rain R, runoff Q, school screening).

What one call of `refresh()` does
---------------------------------
1. Target day = TOMORROW in Asia/Hebron at the time of the call (T11; 23 / 24 / 25 h windows come
   from `src.rain.local_day_window`).
2. Cache / freshness: asks Open-Meteo which ECMWF IFS run is current (`src.rain.model_run_info`,
   `choose_run`: 10-minute wait after a run appears). If a valid bundle for tomorrow made from that
   same model run is already published, nothing is downloaded (`up_to_date`).
3. Otherwise downloads ONE pinned run (`src.rain.fetch_run`, never `best_match`) into a STAGING
   folder, rebuilds R on the master grid from the archived answers only (`build_rain`, nearest model
   grid point, T8), computes Q with the existing SCS-CN function (`src.runoff.runoff_raster`,
   Ia = 0.2 S, NoData stays NoData) and writes the same metadata as notebook 05.
4. Checks before publishing (any failure -> nothing is published, the staging folder is kept for
   inspection and the report says why):
   - every model point has every hour of the window (`points_with_missing_hours == 0`): protects
     against partial or truncated downloads;
   - R covers exactly the valid S cells; Q is NaN exactly where R or S is NaN; 0 <= Q <= R;
     Q = 0 where R <= 0.2 S and Q > 0 where R > 0.2 S (the checks of notebook 05);
   - the shared bundle check `src.forecast_bundle.validate_bundle` (the MCP server uses the same);
   - the school screening table is built from the staged bundle with `src.schools.screening_for_run`.
5. Publication (atomic per file, and in an order that readers can rely on):
   archive run folder -> R point files -> Q raster + metadata -> R raster -> R metadata (the file
   that makes the run discoverable) -> screening table -> pointer `forecast_latest.json`, written to a
   temporary file and renamed (`os.replace`). An existing file is never overwritten: archived runs
   are preserved; a name clash is reported as a failure.
6. When no forecast for tomorrow can be produced (offline, Open-Meteo error, the day not covered by
   the run) the report says so (`no_forecast_available` or `failed`) and the pointer is NOT moved to
   an older day. The MCP server answers tomorrow's question only with a run whose day is tomorrow,
   so an archived run is never presented as tomorrow's forecast.

Nothing here adds science: no threshold, weight or probability; FHI and runoff stay separate.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from src import config
from src.forecast_bundle import BundleError, validate_bundle
from src.grid import read_raster
from src.rain import (_fmt, build_rain, choose_run, fetch_run, forecast_freshness, local_day_window,
                      model_run_info, request_lattice, tomorrow_local)
from src.runoff import runoff_raster, write_raster

LOCK_STALE_S = 2 * 3600          # a lock older than this is considered abandoned (reported)
REPORT_LOG = config.DATA_PROCESSED / "forecast_refresh_log.jsonl"


class RefreshError(RuntimeError):
    """The refresh cannot publish a forecast; the message says why."""


# ---------------------------------------------------------------------------------------------
def _published_runs_for(day: str, rain_out: Path, runoff_out: Path) -> list[dict]:
    """Valid published bundles whose local forecast day is `day` (newest model run last)."""
    found = []
    for meta_path in sorted(Path(rain_out).glob("wb_R_*.json")):
        if meta_path.stem.endswith("_pointid"):
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or meta.get("window_local_date") != day:
            continue
        r = meta_path.with_suffix(".tif")
        q = Path(runoff_out) / f"wb_Q_{meta_path.stem[len('wb_R_'):]}.tif"
        try:
            b = validate_bundle(r, q)
        except BundleError:
            continue
        found.append({"rain_raster": r, "runoff_raster": q, "run_id": b["run_id"], "init_utc": b["init_utc"]})
    return sorted(found, key=lambda d: d["init_utc"] or "")


def _rel(path: Path, base: Path) -> str:
    try:
        return Path(os.path.relpath(path, base)).as_posix()
    except ValueError:                          # another drive (Windows)
        return Path(path).as_posix()


def write_pointer(pointer: Path, run: dict, extra: dict | None = None) -> dict:
    """Write `forecast_latest.json` atomically (temporary file + os.replace)."""
    pointer = Path(pointer)
    body = {"run_id": run["run_id"], "window_local_date": run["window_local_date"],
            "rain_raster": _rel(run["rain_raster"], pointer.parent),
            "runoff_raster": _rel(run["runoff_raster"], pointer.parent),
            "init_utc": run.get("init_utc"), "model": config.RAIN_MODEL,
            "published_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": "written by src.refresh (Step 8.2); readers re-check the bundle, nothing is trusted from here alone",
            **(extra or {})}
    tmp = pointer.with_name(f".{pointer.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(body, indent=2), encoding="utf-8")
    os.replace(tmp, pointer)
    return body


def _acquire_lock(lock: Path, now: float) -> str | None:
    """Create the lock file; returns a warning if a stale lock was replaced. Raises RefreshError if busy."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    warning = None
    if lock.exists():
        age = now - lock.stat().st_mtime
        if age < LOCK_STALE_S:
            raise RefreshError(f"another refresh is running (lock {lock.name}, {int(age)} s old)")
        warning = f"stale lock ({int(age)} s old) replaced"
        lock.unlink()
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps({"pid": os.getpid(), "started_utc": _fmt(datetime.now(timezone.utc))}))
    return warning


def physical_checks(R, S, Q) -> dict:
    """The checks of notebook 05 (no new science): returns {name: bool}."""
    okS = np.isfinite(S)
    okQ = np.isfinite(Q)
    okR = np.isfinite(R)
    below = okQ & (R <= config.IA_RATIO * S)
    return {
        "R covers exactly the valid S cells": bool(np.array_equal(okR, okS)),
        "Q NaN exactly where R or S is NaN": bool(np.array_equal(~okQ, ~okR | ~okS)),
        "0 <= Q <= R": bool(np.all(Q[okQ] >= 0) and np.all(Q[okQ] <= R[okQ])),
        "Q = 0 where R <= 0.2 S": bool(np.all(Q[below] == 0)),
        "Q > 0 where R > 0.2 S": bool(np.all(Q[okQ & ~below] > 0)),
    }


def _publish_file(src: Path, dst: Path, published: list) -> None:
    if dst.exists():
        raise RefreshError(f"{dst.name} already exists; published files are never overwritten")
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)
    published.append(dst)


# ---------------------------------------------------------------------------------------------
def refresh(now: datetime | None = None, session=None, sleep=time.sleep, *,
            archive=None, rain_out=None, runoff_out=None, pointer=None, results=None, processed=None,
            screening: bool = True, S=None, s_profile=None, log_path=None) -> dict:
    """Produce and publish tomorrow's forecast bundle. Never raises for expected failures: returns a report.

    status: `published` | `up_to_date` | `kept_existing` (offline, tomorrow already published) |
            `no_forecast_available` | `failed` | `busy`.
    """
    now = now or datetime.now(timezone.utc)
    archive = Path(archive or config.RAIN_ARCHIVE)
    rain_out = Path(rain_out or config.RAIN_OUT)
    runoff_out = Path(runoff_out or config.RUNOFF_OUT)
    pointer = Path(pointer or config.FORECAST_POINTER)
    results = Path(results or config.RESULTS)
    processed = Path(processed or config.DATA_PROCESSED)
    day = tomorrow_local(now)
    start, end = local_day_window(day)
    report = {"status": None, "checked_utc": _fmt(now), "target_day": day.isoformat(),
              "today_local": forecast_freshness({"window_local_date": day.isoformat()}, now)["today_local"],
              "window_utc": [_fmt(start), _fmt(end)], "window_hours": int((end - start).total_seconds() // 3600),
              "model": config.RAIN_MODEL, "warnings": [], "published_files": [], "pointer": None}
    lock = archive / ".refresh.lock"
    try:
        w = _acquire_lock(lock, time.time())
        if w:
            report["warnings"].append(w)
    except RefreshError as exc:
        report.update(status="busy", reason=str(exc))
        return _finish(report, log_path)
    try:
        return _finish(_refresh_locked(report, now, session, sleep, day, archive, rain_out, runoff_out,
                                       pointer, results, processed, screening, S, s_profile), log_path)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass


def _public(path) -> str:
    """Path relative to the project folder when inside it (no home folder in reports or logs)."""
    try:
        return Path(path).resolve().relative_to(config.ROOT.resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def _finish(report: dict, log_path) -> dict:
    report["published_files"] = [_public(p) for p in report["published_files"]]
    if report.get("staging"):
        report["staging"] = _public(report["staging"])
    path = Path(log_path) if log_path else REPORT_LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in report.items() if k != "physical_checks"}, default=str) + "\n")
    except OSError as exc:
        report["warnings"].append(f"refresh log not written: {exc.__class__.__name__}")
    return report


def _refresh_locked(report, now, session, sleep, day, archive, rain_out, runoff_out, pointer,
                    results, processed, screening, S, s_profile):
    import requests

    existing = _published_runs_for(day.isoformat(), rain_out, runoff_out)
    session = session or requests.Session()
    # --- which model run is current? --------------------------------------------------------
    try:
        info = model_run_info(session, sleep=sleep)
        init = choose_run(info, now)
        report["model_run_utc"] = _fmt(init)
        report["latest_run_on_server_utc"] = info["init_utc"]
    except Exception as exc:                     # offline, DNS, Open-Meteo down, bad JSON
        reason = f"Open-Meteo not reachable ({exc.__class__.__name__})"
        if existing:
            run = existing[-1]
            report.update(status="kept_existing", reason=reason + "; tomorrow's forecast already published is kept",
                          run_id=run["run_id"], model_run_utc=run["init_utc"])
            _ensure_pointer(report, pointer, run, day)
        else:
            report.update(status="no_forecast_available",
                          reason=reason + "; no forecast for tomorrow exists, none is substituted")
        return report
    # --- cache: tomorrow already published from this model run --------------------------------
    same = [e for e in existing if e["init_utc"] == _fmt(init)]
    if same:
        run = same[-1]
        report.update(status="up_to_date", reason="tomorrow's forecast from the current model run is already published",
                      run_id=run["run_id"])
        _ensure_pointer(report, pointer, run, day)
        return report
    # --- produce in staging ------------------------------------------------------------------
    staging = archive.parent / "_refresh_staging" / f"{now:%Y%m%dT%H%M%S}_{uuid.uuid4().hex[:6]}"
    st_archive, st_rain, st_runoff = staging / "archive", staging / "rain", staging / "runoff"
    st_results, st_proc = staging / "results", staging / "processed"
    for d in (st_archive, st_rain, st_runoff, st_results, st_proc):
        d.mkdir(parents=True, exist_ok=True)
    report["staging"] = staging.as_posix()
    try:
        if S is None:
            S, s_profile = read_raster(config.S_PATH)
        lattice = request_lattice(S)
        run_dir = fetch_run(lattice, day=day, archive=st_archive, session=session, sleep=sleep, now=now)
        built = build_rain(run_dir, S, out_dir=st_rain)
        stem = built["stem"]
        manifest = built["manifest"]
        report["run_id"] = manifest["run_id"]
        if manifest["init_utc"] != _fmt(init):
            raise RefreshError(f"downloaded run {manifest['init_utc']} differs from the chosen run {_fmt(init)}")
        if built["points_with_missing_hours"]:
            raise RefreshError(f"{built['points_with_missing_hours']} model points miss hours of the window "
                               "(partial or truncated download); not published")
        R, r_profile = read_raster(st_rain / f"{stem}.tif")
        Q = runoff_raster(R, r_profile, S, s_profile)
        q_stem = stem.replace("wb_R_", "wb_Q_")
        r_meta = json.loads((st_rain / f"{stem}.json").read_text(encoding="utf-8"))
        write_raster(st_runoff / f"{q_stem}.tif", Q,
                     {"variable": "Q direct runoff (SCS-CN)", "R_source": f"{stem}.tif", "S_source": config.S_PATH.name,
                      "ia_ratio": config.IA_RATIO, "model": r_meta["model"], "init_utc": r_meta["init_utc"],
                      "run_id": r_meta["run_id"],
                      "window_start_utc": r_meta["window_start_utc"], "window_end_utc": r_meta["window_end_utc"],
                      "window_local_date": r_meta["window_local_date"], "window_hours": r_meta["window_hours"],
                      "timezone": r_meta["timezone"], "attribution": r_meta["attribution"],
                      "produced_by": "src.refresh (Step 8.2)"})
        Qr, _ = read_raster(st_runoff / f"{q_stem}.tif")
        checks = physical_checks(R, S, Qr)
        report["physical_checks"] = checks
        if not all(checks.values()):
            raise RefreshError("physical checks failed: " + ", ".join(k for k, v in checks.items() if not v))
        bundle = validate_bundle(st_rain / f"{stem}.tif", st_runoff / f"{q_stem}.tif")
        if bundle["window_local_date"] != day.isoformat():
            raise RefreshError(f"bundle day {bundle['window_local_date']} is not tomorrow {day}")
        report["summary"] = {k: built[k] for k in ("n_model_points", "n_points_used", "max_assign_distance_km",
                                                   "R_min_mm", "R_mean_mm", "R_max_mm", "valid_cells")}
        screen_files = []
        if screening:
            from src.schools import screening_for_run, write_screening
            import geopandas as gpd
            schools = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer=config.SCHOOLS_PRIMARY_LAYER)
            table = screening_for_run(st_rain / f"{stem}.tif", st_runoff / f"{q_stem}.tif", schools=schools, S=S)
            screen_files = write_screening(table, schools.geometry.values, csv_dir=st_results, gpkg_dir=st_proc)
            report["screening"] = {"schools": int(len(table)),
                                   "runoff_status_counts": table["runoff_status"].value_counts().to_dict()
                                   if "runoff_status" in table else None}
    except Exception as exc:
        reason = f"{exc.__class__.__name__}: {exc}"
        report.update(status="failed" if not _no_forecast_error(exc) else "no_forecast_available",
                      reason=reason + "; nothing was published, the previous files are unchanged")
        return report

    # --- publish ---------------------------------------------------------------------------------
    published: list = []
    final_run_dir = archive / run_dir.name
    targets = [final_run_dir] + [rain_out / n for n in (f"{stem}_pointid.tif", f"{stem}_pointid.json",
                                                       f"{stem}_points.csv", f"{stem}.tif", f"{stem}.json")]
    targets += [runoff_out / f"{q_stem}.tif", runoff_out / f"{q_stem}.json"]
    targets += [(results if f.suffix == ".csv" else processed) / f.name for f in screen_files]
    clash = [t.name for t in targets if t.exists()]
    if clash:                       # checked BEFORE anything is moved: a clash never half-publishes a run
        report.update(status="failed", reason=f"already published files would be overwritten: {clash}; "
                      "archived files are never overwritten; nothing was published")
        return report
    try:
        archive.mkdir(parents=True, exist_ok=True)
        os.replace(run_dir, final_run_dir)
        published.append(final_run_dir)
        for name in (f"{stem}_pointid.tif", f"{stem}_pointid.json", f"{stem}_points.csv"):
            _publish_file(st_rain / name, rain_out / name, published)
        for name in (f"{q_stem}.tif", f"{q_stem}.json"):
            _publish_file(st_runoff / name, runoff_out / name, published)
        _publish_file(st_rain / f"{stem}.tif", rain_out / f"{stem}.tif", published)
        _publish_file(st_rain / f"{stem}.json", rain_out / f"{stem}.json", published)   # makes it discoverable
        for f in screen_files:
            dst = (results if f.suffix == ".csv" else processed) / f.name
            _publish_file(f, dst, published)
        run = {"run_id": manifest["run_id"], "window_local_date": day.isoformat(), "init_utc": manifest["init_utc"],
               "rain_raster": rain_out / f"{stem}.tif", "runoff_raster": runoff_out / f"{q_stem}.tif"}
        report["pointer"] = write_pointer(pointer, run)
        report.update(status="published", reason="new forecast for tomorrow published")
        shutil.rmtree(staging, ignore_errors=True)
        report.pop("staging", None)
    except Exception as exc:
        report.update(status="failed", reason=f"publication stopped: {exc.__class__.__name__}: {exc}; "
                      "files already moved are listed; the pointer was not changed")
    report["published_files"] = published
    return report


def _no_forecast_error(exc: Exception) -> bool:
    """fetch_run refusals that mean 'this run cannot give tomorrow' (not a software failure)."""
    msg = str(exc)
    return isinstance(exc, ValueError) and ("has already started" in msg or "h after the run" in msg)


def _ensure_pointer(report: dict, pointer: Path, run: dict, day) -> None:
    """Point at tomorrow's published run if the pointer does not already name it."""
    try:
        current = json.loads(Path(pointer).read_text(encoding="utf-8")) if Path(pointer).exists() else {}
    except (OSError, ValueError):
        current = {}
    if current.get("run_id") == run["run_id"] and current.get("window_local_date") == day.isoformat():
        report["pointer"] = current
        return
    report["pointer"] = write_pointer(pointer, {**run, "window_local_date": day.isoformat()})
