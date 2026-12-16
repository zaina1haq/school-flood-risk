"""Step 8.2: automatic refresh of tomorrow's forecast (rain R, runoff Q, school screening).

What one call of `refresh()` does
---------------------------------
1. Target day = TOMORROW in Asia/Hebron at the time of the call (T11; 23 / 24 / 25 h windows come
   from `src.rain.local_day_window`).
2. Recovery (AUD2-F04 and AUD3-F03, 15 Dec):
   a. files of a bundle_schema-2 publication that never finished (no completion manifest, e.g. the
      laptop was switched off mid-publication) are MOVED to `_refresh_staging/_quarantine/` (never
      deleted). They were never visible to readers.
   b. every bundle_schema-2 bundle WITH a manifest is classified (`classify_bundle`):
      `complete` -> untouched; `screening_damaged` (core R/Q, point files and archived download
      exactly as published, school screening missing or changed) -> screening rebuilt in staging
      from the published R/Q, checked, damaged files quarantined, new files moved in, manifest
      rewritten LAST with their checksums; `core_damaged` (a core or point file missing/changed,
      or R/Q failing the shared bundle check) -> rebuilt in staging from the archived download
      ONLY if that download is intact (manifest SHA-256 as recorded, every raw batch present), it
      names the same run (run_id, model run, day, model), the rebuild passes every publication
      check, and it reproduces every SURVIVING published core/point file (same values, grid and
      metadata; only the write stamps `created_utc` / `git_commit` may differ). Then the damaged
      files are quarantined, the rebuilt ones moved in and the manifest rewritten LAST with their
      checksums (same run_id: nothing is fabricated). Otherwise the whole bundle is quarantined
      (manifest first) and the limitation is reported; `manifest_invalid` -> quarantined; `rule_violation` (files as
      published but refused by the current rules) -> left in place and reported.
      Readers stay strict throughout: a bundle is visible only when `validate_published` passes.
   Legacy bundles are never moved.
3. Cache / freshness: asks Open-Meteo which ECMWF IFS run is current (`src.rain.model_run_info`,
   `choose_run`: 10-minute wait after a run appears). If a COMPLETE bundle for tomorrow made from
   that same model run is already published (R, Q, metadata, completion manifest and both school
   screening files), nothing is downloaded (`up_to_date`). If only the screening files are missing
   (an older publication), they are rebuilt from the published bundle and added.
4. Otherwise downloads ONE pinned run (`src.rain.fetch_run`, never `best_match`) into a STAGING
   folder, rebuilds R on the master grid from the archived answers only (`build_rain`, nearest model
   grid point, T8), computes Q with the existing SCS-CN function (`src.runoff.runoff_raster`,
   Ia = 0.2 S, NoData stays NoData) and writes the same metadata as notebook 05, plus the
   mandatory provenance of bundle_schema 2 (`src.forecast_bundle`, AUD2-F05).
5. Checks before publishing (any failure -> nothing is published, the staging folder is kept for
   inspection and the report says why):
   - every model point has every hour of the window (`points_with_missing_hours == 0`): protects
     against partial or truncated downloads;
   - R covers exactly the valid S cells; Q is NaN exactly where R or S is NaN; 0 <= Q <= R;
     Q = 0 where R <= 0.2 S and Q > 0 where R > 0.2 S (the checks of notebook 05);
   - the shared bundle check `src.forecast_bundle.validate_bundle` (the MCP server uses the same);
   - the school screening table is built from the staged bundle with `src.schools.screening_for_run`.
6. Publication = a transaction with one commit point (AUD2-F04):
   point files -> Q -> R -> school screening -> archived download (each `os.replace`, never
   overwriting) -> COMPLETION MANIFEST `wb_R_<stem>.bundle.json` (temporary file + rename; this is
   the commit point) -> pointer `forecast_latest.json` (temporary file + rename).
   Readers (`mcp_server.data`) accept a bundle_schema-2 run only when its manifest exists and every
   listed file still has its recorded size and SHA-256, so files moved before the commit point are
   invisible. If a move fails, the moves already made are undone (rollback to staging); if the
   process dies, step 2 of the next refresh quarantines the leftovers. A name clash with any
   existing file is detected before the first move; existing archives are never overwritten.
7. When no forecast for tomorrow can be produced (offline, Open-Meteo error, the day not covered by
   the run) the report says so (`no_forecast_available` or `failed`) and the pointer is NOT moved to
   an older day. The MCP server answers tomorrow's question only with a run whose day is tomorrow,
   so an archived run is never presented as tomorrow's forecast.
8. Every attempt is appended to `forecast_refresh_log.jsonl` and summarised in
   `forecast_refresh_status.json` next to the pointer (last attempt, last success, last provider
   check; AUD2-F03), written atomically while the lock is held.

Nothing here adds science: no threshold, weight or probability; FHI and runoff stay separate.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from src import config
from src.forecast_bundle import (BUNDLE_SCHEMA, MANIFEST_SUFFIX, REQUIRED_ROLES, SCREENING_ROLES, BundleError,
                                 completion_state, load_pointer, manifest_path, rain_metadata_files,
                                 read_manifest, validate_bundle, validate_published,
                                 write_completion, archive_problem)
from src.grid import read_raster
from src.rain import (_fmt, build_rain, choose_run, fetch_run, forecast_freshness, local_day_window,
                      model_run_info, request_lattice, tomorrow_local)
from src.runoff import runoff_raster, write_raster

LOCK_STALE_S = 2 * 3600          # a lock older than this is considered abandoned (reported)
REPORT_LOG = config.DATA_PROCESSED / "forecast_refresh_log.jsonl"
PRODUCED_BY = "src.refresh (Step 8.2)"
SUCCESS = ("published", "up_to_date")


class RefreshError(RuntimeError):
    """The refresh cannot publish a forecast; the message says why."""


# ---------------------------------------------------------------------------------------------
def bundle_files(r_stem: str, rain_out: Path, runoff_out: Path, results: Path, processed: Path) -> dict:
    """Every published file of one forecast bundle, by role (`r_stem` = 'wb_R_<run>')."""
    q_stem = "wb_Q_" + r_stem[len("wb_R_"):]
    run = r_stem[len("wb_R_"):]
    return {"rain_pointid_metadata": rain_out / f"{r_stem}_pointid.json",
            "rain_pointid_raster": rain_out / f"{r_stem}_pointid.tif",
            "rain_points": rain_out / f"{r_stem}_points.csv",
            "runoff_raster": runoff_out / f"{q_stem}.tif", "runoff_metadata": runoff_out / f"{q_stem}.json",
            "rain_raster": rain_out / f"{r_stem}.tif", "rain_metadata": rain_out / f"{r_stem}.json",
            "screening_csv": results / f"school_screening_nablus_{run}.csv",
            "screening_gpkg": processed / f"school_screening_nablus_{run}.gpkg"}




def _published_runs_for(day: str, rain_out: Path, runoff_out: Path, results: Path | None = None,
                        processed: Path | None = None) -> list[dict]:
    """PUBLISHED bundles (validate_published: complete) whose local forecast day is `day`, newest run last.

    Each entry says which school screening files are missing (`missing_screening`)."""
    found = []
    for meta_path in rain_metadata_files(rain_out):
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(meta, dict) or meta.get("window_local_date") != day:
            continue
        r = meta_path.with_suffix(".tif")
        q = Path(runoff_out) / f"wb_Q_{meta_path.stem[len('wb_R_'):]}.tif"
        try:
            b = validate_published(r, q)
        except BundleError:
            continue
        files = bundle_files(meta_path.stem, Path(rain_out), Path(runoff_out), Path(results or config.RESULTS),
                             Path(processed or config.DATA_PROCESSED))
        missing = [role for role in SCREENING_ROLES if not files[role].exists()
                   or (b["completion"] is not None and role not in b["completion"]["files"])]
        found.append({"rain_raster": r, "runoff_raster": q, "run_id": b["run_id"], "init_utc": b["init_utc"],
                      "schema": b["schema"], "stem": meta_path.stem, "missing_screening": missing,
                      "completion": b["completion"], "files": files})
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
    _atomic_json(pointer, body)
    return body


def _atomic_json(path: Path, body: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _process_exists(pid: int) -> bool:
    """False only when the operating system says that no process has this id; any doubt counts as running."""
    if sys.platform == "win32":                    # os.kill(pid, 0) would END the process on Windows
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        h = k.OpenProcess(0x00100000, False, int(pid))                    # SYNCHRONIZE
        if not h:
            return ctypes.get_last_error() != 87                          # 87 = no such process; 5 = exists, no access
        try:
            return k.WaitForSingleObject(ctypes.c_void_p(h), 0) != 0      # 0 = it has already ended
        finally:
            k.CloseHandle(ctypes.c_void_p(h))
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _lock_owner_is_gone(lock: Path) -> bool:
    """The lock names its process and that process no longer exists (killed, power loss). An unreadable lock proves nothing."""
    try:
        pid = json.loads(lock.read_text(encoding="utf-8")).get("pid")
    except (OSError, ValueError, AttributeError):
        return False
    return isinstance(pid, int) and pid > 0 and not _process_exists(pid)


def _acquire_lock(lock: Path, now: float) -> str | None:
    """Create the lock file; returns a warning if a stale lock was replaced. Raises RefreshError if busy."""
    lock.parent.mkdir(parents=True, exist_ok=True)
    warning = None
    if lock.exists():
        age = now - lock.stat().st_mtime
        dead = _lock_owner_is_gone(lock)
        if age < LOCK_STALE_S and not dead:
            raise RefreshError(f"another refresh is running (lock {lock.name}, {int(age)} s old)")
        warning = (f"lock of a stopped refresh process ({int(age)} s old) replaced" if dead else
                   f"stale lock ({int(age)} s old) replaced")
        lock.unlink()
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:                       # another process took it between the check and here
        raise RefreshError(f"another refresh is running (lock {lock.name} just created)") from None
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


def _move(src: Path, dst: Path) -> None:
    """One publication step: atomic rename that never overwrites (tests inject failures here)."""
    if dst.exists():
        raise RefreshError(f"{dst.name} already exists; published files are never overwritten")
    dst.parent.mkdir(parents=True, exist_ok=True)
    os.replace(src, dst)


# ---------------------------------------------------------------------------------------------
def recover_partial(rain_out: Path, runoff_out: Path, results: Path, processed: Path, archive: Path,
                    quarantine_root: Path) -> list[dict]:
    """Quarantine the files of bundle_schema-2 publications that never reached their commit point.

    Only files whose metadata declares bundle_schema 2 AND whose bundle has NO completion manifest
    are moved (with the archived download named in their metadata). A bundle with a manifest, even
    a damaged one, and every legacy bundle stay where they are (readers refuse damaged ones)."""
    stems: dict = {}
    for folder, prefix in ((Path(rain_out), "wb_R_"), (Path(runoff_out), "wb_Q_")):
        if not folder.exists():
            continue
        for j in folder.glob(prefix + "*.json"):
            if j.name.endswith(MANIFEST_SUFFIX):
                continue
            try:
                meta = json.loads(j.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(meta, dict) or meta.get("bundle_schema") != BUNDLE_SCHEMA:
                continue
            stem = j.stem[:-len("_pointid")] if j.stem.endswith("_pointid") else j.stem
            r_stem = "wb_R_" + stem[len(prefix):]
            arch = meta.get("archive_run") if isinstance(meta.get("archive_run"), str) else None
            stems[r_stem] = stems.get(r_stem) or arch
    moved = []
    for r_stem, arch in sorted(stems.items()):
        if manifest_path(Path(rain_out) / f"{r_stem}.tif").exists():
            continue
        qdir = Path(quarantine_root) / f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{r_stem}_{uuid.uuid4().hex[:4]}"
        files = list(bundle_files(r_stem, Path(rain_out), Path(runoff_out), Path(results),
                                  Path(processed)).values())
        if arch and Path(arch).name == arch and (Path(archive) / arch).is_dir():
            files.append(Path(archive) / arch)
        done = []
        for f in files:
            if f.exists():
                qdir.mkdir(parents=True, exist_ok=True)
                os.replace(f, qdir / f.name)
                done.append(f.name)
        moved.append({"stem": r_stem, "quarantined": done, "to": qdir})
    return moved


# ---------------------------------------------------------------------------------------------
def refresh(now: datetime | None = None, session=None, sleep=time.sleep, *,
            archive=None, rain_out=None, runoff_out=None, pointer=None, results=None, processed=None,
            screening: bool = True, S=None, s_profile=None, log_path=None, status_path=None) -> dict:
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
    status_path = Path(status_path or pointer.with_name(config.FORECAST_STATUS_NAME))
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
        return _finish(report, log_path)            # the running refresh owns the status file
    try:
        try:
            _refresh_locked(report, now, session, sleep, day, archive, rain_out, runoff_out,
                            pointer, results, processed, screening, S, s_profile)
        except Exception as exc:                    # a bug must still leave a report and a status
            report.update(status="failed", reason=f"unexpected {exc.__class__.__name__}: {exc}")
        _write_status(status_path, report)
        return _finish(report, log_path)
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
    for r in report.get("recovered", []):
        r["to"] = _public(r["to"])
    path = Path(log_path) if log_path else REPORT_LOG
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({k: v for k, v in report.items() if k != "physical_checks"}, default=str) + "\n")
    except OSError as exc:
        report["warnings"].append(f"refresh log not written: {exc.__class__.__name__}")
    return report


def _write_status(path: Path, report: dict) -> None:
    """`forecast_refresh_status.json`: last attempt, last success, last provider check (AUD2-F03)."""
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        old = {}
    st = old if isinstance(old, dict) else {}
    st.update(last_attempt_utc=report["checked_utc"], last_attempt_status=report["status"],
              last_attempt_reason=report.get("reason"), last_attempt_target_day=report["target_day"])
    if report["status"] in SUCCESS:
        st.update(last_success_utc=report["checked_utc"], last_success_status=report["status"],
                  last_success_run_id=report.get("run_id"), last_success_target_day=report["target_day"],
                  last_success_model_run_utc=report.get("model_run_utc"))
    if report.get("latest_run_on_server_utc"):
        st.update(provider_checked_utc=report["checked_utc"],
                  provider_latest_run_utc=report["latest_run_on_server_utc"],
                  provider_chosen_run_utc=report.get("model_run_utc"))
    if report.get("provider_error"):
        st.update(provider_last_error_utc=report["checked_utc"], provider_last_error=report["provider_error"])
    st["note"] = "written by src.refresh; times are UTC; the MCP server reads it, never the provider"
    try:
        _atomic_json(path, st)
    except OSError as exc:
        report["warnings"].append(f"refresh status not written: {exc.__class__.__name__}")


def _refresh_locked(report, now, session, sleep, day, archive, rain_out, runoff_out, pointer,
                    results, processed, screening, S, s_profile):
    import requests

    staging_root = archive.parent / "_refresh_staging"
    recovered = recover_partial(rain_out, runoff_out, results, processed, archive, staging_root / "_quarantine")
    if recovered:
        report["recovered"] = recovered
        report["warnings"].append(f"{len(recovered)} unfinished publication(s) moved to quarantine")
    repaired = recover_damaged(rain_out, runoff_out, results, processed, staging_root, now, S=S,
                               s_profile=s_profile)
    if repaired:
        report["damaged_bundles"] = repaired
        for e in repaired:
            report["warnings"].append(f"damaged bundle {e['stem']}: {e['state']} -> {e['action']}")
    existing = _published_runs_for(day.isoformat(), rain_out, runoff_out, results, processed)
    session = session or requests.Session()
    # --- which model run is current? --------------------------------------------------------
    try:
        info = model_run_info(session, sleep=sleep)
        init = choose_run(info, now)
        report["model_run_utc"] = _fmt(init)
        report["latest_run_on_server_utc"] = info["init_utc"]
    except Exception as exc:                     # offline, DNS, Open-Meteo down, bad JSON
        reason = f"Open-Meteo not reachable ({exc.__class__.__name__})"
        report["provider_error"] = reason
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
        if screening and run["missing_screening"]:
            try:
                _restore_screening(run, report, staging_root, now, S)
            except Exception as exc:
                report.update(status="failed", run_id=run["run_id"],
                              reason=f"the bundle is published but its school screening could not be completed "
                                     f"({exc.__class__.__name__}: {exc}); not reported as up to date")
                return report
        report.update(status="up_to_date", reason="tomorrow's forecast from the current model run is already published",
                      run_id=run["run_id"])
        _ensure_pointer(report, pointer, run, day)
        return report
    # --- produce in staging ------------------------------------------------------------------
    staging = staging_root / f"{now:%Y%m%dT%H%M%S}_{uuid.uuid4().hex[:6]}"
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
        built = build_rain(run_dir, S, out_dir=st_rain,
                           extra_tags={"bundle_schema": BUNDLE_SCHEMA, "archive_run": run_dir.name,
                                       "produced_by": PRODUCED_BY})
        stem = built["stem"]
        manifest = built["manifest"]
        report["run_id"] = manifest["run_id"]
        if manifest["init_utc"] != _fmt(init):
            raise RefreshError(f"downloaded run {manifest['init_utc']} differs from the chosen run {_fmt(init)}")
        if built["points_with_missing_hours"]:
            raise RefreshError(f"{built['points_with_missing_hours']} model points miss hours of the window "
                               "(partial or truncated download); not published")
        R, Qr, r_meta, q_stem = _runoff_from_staged_rain(stem, st_rain, st_runoff, S, s_profile)
        checks = physical_checks(R, S, Qr)
        report["physical_checks"] = checks
        if not all(checks.values()):
            raise RefreshError("physical checks failed: " + ", ".join(k for k, v in checks.items() if not v))
        bundle = validate_bundle(st_rain / f"{stem}.tif", st_runoff / f"{q_stem}.tif")
        if bundle["window_local_date"] != day.isoformat():
            raise RefreshError(f"bundle day {bundle['window_local_date']} is not tomorrow {day}")
        report["summary"] = {k: built[k] for k in ("n_model_points", "n_points_used", "max_assign_distance_km",
                                                   "R_min_mm", "R_mean_mm", "R_max_mm", "valid_cells")}
        if screening:
            _screening(st_rain / f"{stem}.tif", st_runoff / f"{q_stem}.tif", S, st_results, st_proc, report)
    except Exception as exc:
        reason = f"{exc.__class__.__name__}: {exc}"
        report.update(status="failed" if not _no_forecast_error(exc) else "no_forecast_available",
                      reason=reason + "; nothing was published, the previous files are unchanged")
        return report

    # --- publish: moves, then the completion manifest (commit point), then the pointer ----------
    final = bundle_files(stem, rain_out, runoff_out, results, processed)
    staged = bundle_files(stem, st_rain, st_runoff, st_results, st_proc)
    roles = [r for r in final if r not in SCREENING_ROLES or screening]
    plan = [(staged[r], final[r]) for r in roles] + [(run_dir, archive / run_dir.name)]
    commit = manifest_path(final["rain_raster"])
    clash = [d.name for _, d in plan if d.exists()] + ([commit.name] if commit.exists() else [])
    if clash:                       # checked BEFORE anything is moved: a clash never half-publishes a run
        damaged = [e for e in report.get("damaged_bundles", []) if e["stem"] == stem]
        why = (f"; the bundle there is damaged ({damaged[0]['state']}) and its recovery did not finish: "
               f"{damaged[0].get('error') or damaged[0]['action']}") if damaged else ""
        report.update(status="failed", reason=f"already published files would be overwritten: {clash}; "
                      "archived files are never overwritten; nothing was published" + why)
        return report
    done: list = []
    try:
        archive.mkdir(parents=True, exist_ok=True)
        for src, dst in plan:
            _move(src, dst)
            done.append((src, dst))
        write_completion(final["rain_raster"], {r: final[r] for r in roles}, {"archive_run": archive / run_dir.name},
                         {"run_id": manifest["run_id"], "init_utc": manifest["init_utc"],
                          "window_local_date": day.isoformat(), "model": r_meta["model"],
                          "screening": bool(screening)})
    except Exception as exc:
        rolled = _rollback(done)
        report.update(status="failed", reason=f"publication stopped before its commit point: "
                      f"{exc.__class__.__name__}: {exc}; " + (
                          "every file already moved was moved back to staging; nothing is published"
                          if rolled else "the files left behind are invisible to readers (no completion "
                          "manifest) and are quarantined by the next refresh"))
        report["published_files"] = [] if rolled else [d for _, d in done]
        return report
    report["published_files"] = [d for _, d in done] + [commit]
    report.update(status="published", reason="new forecast for tomorrow published")
    run = {"run_id": manifest["run_id"], "window_local_date": day.isoformat(), "init_utc": manifest["init_utc"],
           "rain_raster": final["rain_raster"], "runoff_raster": final["runoff_raster"]}
    try:
        report["pointer"] = write_pointer(pointer, run)
    except Exception as exc:        # the bundle is complete and discoverable; the next refresh fixes the pointer
        report["warnings"].append(f"pointer_not_updated: {exc.__class__.__name__}: {exc}")
    shutil.rmtree(staging, ignore_errors=True)
    report.pop("staging", None)
    return report


def _runoff_from_staged_rain(stem: str, st_rain: Path, st_runoff: Path, S, s_profile):
    """Q from the staged R with the existing SCS-CN function, written with the bundle_schema-2 metadata."""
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
                  "bundle_schema": BUNDLE_SCHEMA, "produced_by": PRODUCED_BY})
    Qr, _ = read_raster(st_runoff / f"{q_stem}.tif")
    return R, Qr, r_meta, q_stem


def _rollback(done: list) -> bool:
    """Move published files back to staging, newest first. True when everything went back."""
    ok = True
    for src, dst in reversed(done):
        try:
            os.replace(dst, src)
        except OSError:
            ok = False
    return ok


def _screening(r_tif: Path, q_tif: Path, S, csv_dir: Path, gpkg_dir: Path, report: dict) -> list:
    from src.schools import screening_for_run, write_screening
    import geopandas as gpd
    schools = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer=config.SCHOOLS_PRIMARY_LAYER)
    table = screening_for_run(r_tif, q_tif, schools=schools, S=S)
    files = write_screening(table, schools.geometry.values, csv_dir=csv_dir, gpkg_dir=gpkg_dir)
    report["screening"] = {"schools": int(len(table)),
                           "runoff_status_counts": table["runoff_status"].value_counts().to_dict()
                           if "runoff_status" in table else None}
    return list(files)


def _restore_screening(run: dict, report: dict, staging_root: Path, now, S) -> None:
    """Add the missing school screening files of an already published bundle (no new download)."""
    staging = staging_root / f"{now:%Y%m%dT%H%M%S}_screening_{uuid.uuid4().hex[:6]}"
    st_results, st_proc = staging / "results", staging / "processed"
    for d in (st_results, st_proc):
        d.mkdir(parents=True, exist_ok=True)
    if S is None:
        S, _ = read_raster(config.S_PATH)
    _screening(run["rain_raster"], run["runoff_raster"], S, st_results, st_proc, report)
    files = run["files"]
    added = []
    for role, folder in (("screening_csv", st_results), ("screening_gpkg", st_proc)):
        if not files[role].exists():
            _move(folder / files[role].name, files[role])
            added.append(files[role])
    if run["completion"] is not None:          # bundle_schema 2: the manifest now lists the screening too
        listed = {role: files[role] for role in files if role in run["completion"]["files"] or role in SCREENING_ROLES}
        entry = (run["completion"].get("dirs") or {}).get("archive_run")
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):     # AUD3-F02 guard
            raise BundleError(f"{manifest_path(run['rain_raster']).name} has no archive_run entry; "
                              "the manifest is malformed and is not rewritten")
        archive_dir = manifest_path(run["rain_raster"]).parent / entry["path"]
        write_completion(run["rain_raster"], listed, {"archive_run": archive_dir},
                         {k: run["completion"][k] for k in ("run_id", "init_utc", "window_local_date", "model")}
                         | {"screening": True})
    report["published_files"] += added
    report["warnings"].append("screening_outputs_restored")
    shutil.rmtree(staging, ignore_errors=True)


# --------------------------------------------------------------------------------------------- AUD3-F03
def classify_bundle(r_tif: Path, q_tif: Path) -> dict:
    """State of a bundle_schema-2 bundle that HAS a completion manifest (for the refresh's recovery only).

    complete | screening_damaged | core_damaged | manifest_invalid | rule_violation, with per-role problems.
    Readers never use this: they use the all-or-nothing `validate_published`."""
    core_error = None
    try:
        b = validate_bundle(r_tif, q_tif)
        identity = {**{k: b["r_meta"].get(k) for k in ("run_id", "init_utc", "window_local_date", "model")},
                    "archive_run": b["r_meta"].get("archive_run")}
    except BundleError as exc:
        core_error, identity = str(exc), None          # R/Q unreadable or provenance edited: judge by checksums
    try:
        m = read_manifest(r_tif, identity=identity)
    except BundleError as exc:
        return {"state": "manifest_invalid", "problems": {"manifest": str(exc)}, "manifest": None}
    problems = completion_state(r_tif, q_tif, m)
    if any(r in problems for r in REQUIRED_ROLES + ("archive_run",)):
        state = "core_damaged"
    elif core_error:                                   # every file as published, yet refused by today's rules
        state = "rule_violation"
    elif problems:
        state = "screening_damaged"
    else:
        state = "complete"
    if core_error:
        problems["bundle_check"] = core_error
    return {"state": state, "problems": problems, "manifest": m}


def recover_damaged(rain_out: Path, runoff_out: Path, results: Path, processed: Path, staging_root: Path, now,
                    S=None, s_profile=None) -> list[dict]:
    """Repair or quarantine damaged PUBLISHED bundle_schema-2 bundles (module docstring, step 2b).

    Never deletes: replaced or refused files go to `<staging_root>/_quarantine/`. Returns one entry per
    bundle that was not complete: stem, state, problems, action, (error), (quarantined)."""
    out = []
    quarantine_root = Path(staging_root) / "_quarantine"
    for mp in sorted(Path(rain_out).glob("wb_R_*" + MANIFEST_SUFFIX)):
        r_stem = mp.name[:-len(MANIFEST_SUFFIX)]
        r_tif = Path(rain_out) / f"{r_stem}.tif"
        q_tif = Path(runoff_out) / f"wb_Q_{r_stem[len('wb_R_'):]}.tif"
        files = bundle_files(r_stem, Path(rain_out), Path(runoff_out), Path(results), Path(processed))
        c = classify_bundle(r_tif, q_tif)
        if c["state"] == "complete":
            continue
        entry = {"stem": r_stem, "state": c["state"], "problems": c["problems"], "action": None}
        out.append(entry)
        if c["state"] == "rule_violation":
            entry["action"] = "left_in_place"
            entry["error"] = ("files are exactly as published but the bundle fails the current rules; nothing is "
                              "moved or rebuilt; readers refuse it")
            continue
        if c["state"] == "manifest_invalid":
            entry["quarantined"] = _quarantine_bundle(r_stem, files, quarantine_root, now)
            entry["action"] = "quarantined"
            entry["error"] = "the completion manifest cannot be trusted; nothing is rebuilt from it"
            continue
        if S is None:
            S, s_profile = read_raster(config.S_PATH)
        try:
            if c["state"] == "screening_damaged":
                entry["replaced"] = _repair_screening(r_tif, q_tif, files, c["manifest"], c["problems"],
                                                     staging_root, quarantine_root, now, S)
                entry["action"] = "screening_rebuilt"
            else:
                entry["replaced"] = _repair_core(r_stem, r_tif, q_tif, files, c["manifest"], c["problems"],
                                                staging_root, quarantine_root, now, S, s_profile)
                entry["action"] = "core_restored_from_archive"
        except (RefreshError, BundleError) as exc:     # definitive: cannot be repaired without fabricating
            entry["error"] = f"{exc.__class__.__name__}: {exc}"
            if c["state"] == "core_damaged":
                entry["quarantined"] = _quarantine_bundle(r_stem, files, quarantine_root, now)
                entry["action"] = "quarantined_not_rebuilt"
            else:
                entry["action"] = "repair_failed_left_in_place"
        except Exception as exc:                        # transient (disk, layer unreadable): retried next time
            entry["error"] = f"{exc.__class__.__name__}: {exc}"
            entry["action"] = "repair_failed_left_in_place"
    return out


def _qdir(quarantine_root: Path, now, r_stem: str, what: str) -> Path:
    return Path(quarantine_root) / f"{now:%Y%m%dT%H%M%S}_{r_stem}_{what}_{uuid.uuid4().hex[:4]}"


def _quarantine_bundle(r_stem: str, files: dict, quarantine_root: Path, now) -> list[str]:
    """Move a bundle's manifest FIRST (it stops being published), then its files. The archived download stays."""
    qdir = _qdir(quarantine_root, now, r_stem, "damaged")
    moved = []
    for f in [manifest_path(files["rain_raster"])] + [files[r] for r in files]:
        if f.exists():
            qdir.mkdir(parents=True, exist_ok=True)
            os.replace(f, qdir / f.name)
            moved.append(f.name)
    return moved


def _check_screening_outputs(csv: Path, gpkg: Path, report: dict) -> None:
    """The rebuilt screening files exist, are not empty and the table has one row per screened school."""
    import pandas as pd
    for f in (csv, gpkg):
        if not f.is_file() or f.stat().st_size == 0:
            raise RefreshError(f"rebuilt screening output {f.name} is missing or empty")
    n = (report.get("screening") or {}).get("schools")
    try:
        rows = len(pd.read_csv(csv))
    except Exception as exc:
        raise RefreshError(f"rebuilt screening table {csv.name} unreadable ({exc.__class__.__name__})") from None
    if n is not None and rows != n:
        raise RefreshError(f"rebuilt screening table has {rows} rows for {n} schools")


def _repair_screening(r_tif, q_tif, files, m, problems, staging_root, quarantine_root, now, S) -> list[str]:
    """Rebuild the school screening of a bundle whose core is exactly as published; manifest rewritten last."""
    staging = Path(staging_root) / f"{now:%Y%m%dT%H%M%S}_repair_screening_{uuid.uuid4().hex[:6]}"
    st_results, st_proc = staging / "results", staging / "processed"
    for d in (st_results, st_proc):
        d.mkdir(parents=True, exist_ok=True)
    rep: dict = {}
    _screening(r_tif, q_tif, S, st_results, st_proc, rep)
    staged = {"screening_csv": st_results / files["screening_csv"].name,
              "screening_gpkg": st_proc / files["screening_gpkg"].name}
    _check_screening_outputs(staged["screening_csv"], staged["screening_gpkg"], rep)
    _swap_in(staged, files, SCREENING_ROLES, quarantine_root, now, Path(r_tif).stem)
    _rewrite_manifest(r_tif, files, m, now, "school screening rebuilt from the published R/Q (AUD3-F03)")
    validate_published(r_tif, q_tif)                 # the repaired bundle is visible only if this passes
    shutil.rmtree(staging, ignore_errors=True)
    return list(SCREENING_ROLES)


def _repair_core(r_stem, r_tif, q_tif, files, m, problems, staging_root, quarantine_root, now, S,
                 s_profile) -> list[str]:
    """Rebuild R/Q/point files from the archived download; publish them only if byte-identical to the record."""
    base = manifest_path(r_tif).parent
    a = m["dirs"]["archive_run"]
    archive_dir = base / a["path"]
    prob = archive_problem(archive_dir, a["manifest_sha256"])
    if prob:
        raise RefreshError(f"the original model run cannot be rebuilt: {prob}")
    arch = json.loads((archive_dir / "manifest.json").read_text(encoding="utf-8"))
    for k in ("run_id", "init_utc", "window_local_date", "model"):
        if arch.get(k) != m[k]:
            raise RefreshError(f"the manifest and its archived download disagree on {k}")
    staging = Path(staging_root) / f"{now:%Y%m%dT%H%M%S}_repair_core_{uuid.uuid4().hex[:6]}"
    st_rain, st_runoff, st_results, st_proc = (staging / x for x in ("rain", "runoff", "results", "processed"))
    for d in (st_rain, st_runoff, st_results, st_proc):
        d.mkdir(parents=True, exist_ok=True)
    built = build_rain(archive_dir, S, out_dir=st_rain,
                       extra_tags={"bundle_schema": BUNDLE_SCHEMA, "archive_run": archive_dir.name,
                                   "produced_by": PRODUCED_BY})
    if built["stem"] != r_stem:
        raise RefreshError(f"the archived download rebuilds {built['stem']}, not {r_stem}")
    R, Qr, _, _ = _runoff_from_staged_rain(r_stem, st_rain, st_runoff, S, s_profile)
    checks = physical_checks(R, S, Qr)
    if not all(checks.values()):
        raise RefreshError("rebuilt bundle fails the physical checks")
    staged = bundle_files(r_stem, st_rain, st_runoff, st_results, st_proc)
    validate_bundle(staged["rain_raster"], staged["runoff_raster"])
    damaged = [r for r in REQUIRED_ROLES if r in problems]
    differ = [r for r in REQUIRED_ROLES if r not in damaged and not equivalent(staged[r], files[r])]
    if differ:
        raise RefreshError(f"the rebuild from the archived download does not reproduce the published {differ}; "
                           "no different file is substituted")
    screening_bad = [r for r in SCREENING_ROLES if r in problems]
    if screening_bad:
        rep: dict = {}
        _screening(staged["rain_raster"], staged["runoff_raster"], S, st_results, st_proc, rep)
        _check_screening_outputs(staged["screening_csv"], staged["screening_gpkg"], rep)
    _swap_in(staged, files, damaged, quarantine_root, now, r_stem)
    if screening_bad:
        _swap_in(staged, files, SCREENING_ROLES, quarantine_root, now, r_stem)
    _rewrite_manifest(r_tif, files, m, now, f"{damaged} rebuilt from the archived download {archive_dir.name} "
                      "(same run; surviving files reproduced)" + ("; school screening rebuilt" if screening_bad
                                                                   else "") + " (AUD3-F03)")
    validate_published(r_tif, q_tif)
    shutil.rmtree(staging, ignore_errors=True)
    return damaged + (list(SCREENING_ROLES) if screening_bad else [])


VOLATILE_META = ("created_utc", "git_commit")    # write stamps of src.runoff.write_raster, not content


def equivalent(a: Path, b: Path) -> bool:
    """Same content: rasters with the same grid, values (NaN where NaN) and tags; JSON with the same fields;
    other files byte-identical. Only the write stamps VOLATILE_META may differ."""
    a, b = Path(a), Path(b)
    try:
        if a.suffix == ".json":
            ja, jb = (json.loads(x.read_text(encoding="utf-8")) for x in (a, b))
            return ({k: v for k, v in ja.items() if k not in VOLATILE_META}
                    == {k: v for k, v in jb.items() if k not in VOLATILE_META})
        if a.suffix == ".tif":
            import rasterio
            with rasterio.open(a) as ra, rasterio.open(b) as rb:
                same_grid = (ra.shape == rb.shape and ra.transform == rb.transform and ra.crs == rb.crs
                             and ra.dtypes == rb.dtypes
                             and np.array_equal([ra.nodata], [rb.nodata], equal_nan=True))
                ta = {k: v for k, v in ra.tags().items() if k not in VOLATILE_META}
                tb = {k: v for k, v in rb.tags().items() if k not in VOLATILE_META}
                return same_grid and ta == tb and np.array_equal(ra.read(), rb.read(), equal_nan=True)
        return a.read_bytes() == b.read_bytes()
    except Exception:
        return False


def _swap_in(staged: dict, files: dict, roles, quarantine_root: Path, now, r_stem: str) -> None:
    """Quarantine the current file of each role (if any), then move the staged one in (never overwriting)."""
    qdir = _qdir(quarantine_root, now, r_stem, "replaced")
    for role in roles:
        if files[role].exists():
            qdir.mkdir(parents=True, exist_ok=True)
            os.replace(files[role], qdir / files[role].name)
        _move(staged[role], files[role])


def _rewrite_manifest(r_tif, files: dict, m: dict, now, note: str) -> None:
    """Rewrite the completion manifest LAST with the current checksums (same identity and archive entry)."""
    roles = list(REQUIRED_ROLES) + (list(SCREENING_ROLES) if m["screening"] else [])
    archive_dir = manifest_path(r_tif).parent / m["dirs"]["archive_run"]["path"]
    write_completion(r_tif, {r: files[r] for r in roles}, {"archive_run": archive_dir},
                     {k: m[k] for k in ("run_id", "init_utc", "window_local_date", "model", "screening")}
                     | {"published_utc": m.get("published_utc"), "repaired_utc": _fmt(now), "repair": note})


def _no_forecast_error(exc: Exception) -> bool:
    """fetch_run refusals that mean 'this run cannot give tomorrow' (not a software failure)."""
    msg = str(exc)
    return isinstance(exc, ValueError) and ("has already started" in msg or "h after the run" in msg)


def _ensure_pointer(report: dict, pointer: Path, run: dict, day) -> None:
    """Point at tomorrow's published run if the pointer does not already name it (AUD2-F06: any bad pointer
    content - wrong JSON, a list, missing fields, bad paths - is replaced, never raised)."""
    current, _, problem = load_pointer(pointer)
    if problem:
        report["warnings"].append(f"invalid pointer replaced: {problem}")
    if current and current.get("run_id") == run["run_id"] and current.get("window_local_date") == day.isoformat():
        report["pointer"] = current
        return
    report["pointer"] = write_pointer(pointer, {**run, "window_local_date": day.isoformat()})
