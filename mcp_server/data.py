"""Data access for the MCP tools: layers, forecast runs, scenarios (MCP Part A, step A1).

What this module does
---------------------
1. Loads the static layers ONCE and keeps them in memory (S, FHI, FHI class, governorates,
   schools). Every raster is checked to be on the master grid (T8).
2. Finds the forecast runs that exist on disk and decides which one a tool may use:
   - the pointer file `config.FORECAST_POINTER` (written by Step 8.2 `refresh()`) is read on
     every call; if it names a valid run, that run is preferred;
   - without a pointer, runs are discovered from their metadata files (`.json` next to each
     raster). Only runs with a local forecast day (`window_local_date`, decision T11) qualify;
     the older "next 24 h" runs of 11 Dec are ignored.
3. Applies the freshness rule of `src.rain.forecast_freshness` at CALL time. A request for
   tomorrow's forecast is answered only with a run whose day is tomorrow (Asia/Hebron). An
   archived run is used only when the caller names its date or run id explicitly, and it is
   then labelled "ARCHIVED". This is the rule: never present an archived forecast as tomorrow's.
4. Checks every run with the shared `src.forecast_bundle.validate_published` (15 Dec, F01; 15 Dec
   AUD2-F04/F05): R and Q must belong to the same forecast (Q made from this R, same day, model run
   and window, both on the master grid), carry the mandatory provenance, and a bundle_schema-2 run
   must have its completion manifest (a run whose publication has not finished is invisible).
   Inconsistent, incomplete or unreadable runs are skipped and reported, never mixed.
4b. Freshness (AUD2-F03): `forecast_freshness_info` separates three questions: does this run target
   tomorrow; is it the newest validated run on this machine; and is it the newest run the provider
   had when the refresh last asked (`forecast_refresh_status.json`; the MCP server itself never
   contacts the provider, and says so when that check is missing or failed). No freshness
   threshold is applied: ages and times are reported, not judged.
5. Caches the rasters of a run by the identity of both files (path, modification time in ns,
   size). When the pointer changes or a file is rewritten, the key changes and the new data is
   loaded (cache invalidation).
6. Builds hypothetical uniform-rain scenarios with the validated `run_uniform` (cached per mm).

Nothing here computes new science: Q of a forecast is read from its validated raster, Q of a
scenario comes from `src.runoff.run_uniform` (= `scs_runoff`), classes from `src.fhi.classify_fhi`.
"""
from __future__ import annotations

import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np

from src import config
from src.fhi import classify_fhi
from src.forecast_bundle import (BUNDLE_SCHEMA, BundleError, file_identity, load_pointer, manifest_path, parse_utc,
                                 rain_metadata_files, validate_published)
from src.grid import assert_on_master_grid, read_raster
from src.rain import forecast_freshness
from src.runoff import run_uniform, uniform_rain

SCENARIO_MAX_MM = 500.0     # input check only (approved 14 Dec), NOT a hazard threshold
_LOCK = threading.Lock()


class DataUnavailable(Exception):
    """A required local dataset is missing on this machine."""


# ---------------------------------------------------------------------------------------
# Static layers
def _require(path: Path) -> Path:
    if not Path(path).exists():
        from mcp_server.responses import public_path
        raise DataUnavailable(f"missing dataset: {public_path(path)}")
    return Path(path)


@lru_cache(maxsize=1)
def static_grids() -> dict:
    """S, FHI and FHI class on the master grid (NaN = NoData; class 0 = no data)."""
    S, s_prof = read_raster(_require(config.S_PATH))
    F, f_prof = read_raster(_require(config.FHI_PATH))
    assert_on_master_grid(s_prof)
    assert_on_master_grid(f_prof)
    return {"S": S, "S_profile": s_prof, "FHI": F, "FHI_class": classify_fhi(F)}


@lru_cache(maxsize=1)
def governorates():
    """COD-AB ADM2 polygons in EPSG:28191 (17 features incl. Latrun `XJL`)."""
    import geopandas as gpd
    g = gpd.read_file(_require(config.BOUNDARIES_ADM2_PATH)).to_crs(config.CRS)
    return g[["adm2_pcode", "adm2_name", "adm2_srcid", "adm1_name", "geometry"]].copy()


@lru_cache(maxsize=1)
def schools():
    """Primary MoE school layer (T6), EPSG:28191, 323 points."""
    import geopandas as gpd
    s = gpd.read_file(_require(config.SCHOOLS_PRIMARY_PATH), layer=config.SCHOOLS_PRIMARY_LAYER)
    return s.to_crs(config.CRS)


# ---------------------------------------------------------------------------------------
# Forecast runs
@dataclass(frozen=True)
class ForecastRun:
    run_id: str
    window_local_date: str
    init_utc: str
    rain_path: str
    runoff_path: str
    rain_meta: dict = field(hash=False, compare=False)
    runoff_meta: dict = field(hash=False, compare=False)
    found_by: str = "discovery"          # "pointer" or "discovery"
    schema: object = None                # 2 or "legacy-1" (src.forecast_bundle)
    published_utc: str | None = None     # from the completion manifest (bundle_schema 2)

    def file_key(self) -> tuple:
        """Cache key: identity (absolute path, mtime in ns, size) of BOTH rasters (F10.4 / F10.5)."""
        return (file_identity(self.rain_path), file_identity(self.runoff_path))


def _load_json(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def _run_from_bundle(rain_tif, q_tif, found_by: str) -> ForecastRun:
    """Validate R + Q (shared check, provenance and completion) and build the run. Raises BundleError."""
    b = validate_published(rain_tif, q_tif)
    if b["kind"] != "forecast":
        raise BundleError("a scenario raster is not a forecast run")
    if not b["run_id"]:
        raise BundleError(f"{Path(rain_tif).with_suffix('.json').name}: no run_id")
    return ForecastRun(b["run_id"], b["window_local_date"], b["init_utc"] or "", str(rain_tif), str(q_tif),
                       b["r_meta"], b["q_meta"], found_by=found_by, schema=b["schema"],
                       published_utc=(b["completion"] or {}).get("published_utc"))


def discover_runs(rain_dir=None, runoff_dir=None, problems: list | None = None) -> list[ForecastRun]:
    """All complete and CONSISTENT forecast runs on disk (R + Q + metadata, one local day).

    Sorted oldest -> newest by (forecast day, model run time). A run whose files are unreadable or
    inconsistent (F01, F10.1) is skipped; its reason is appended to `problems` when given, so one
    bad file never hides the other runs.
    """
    rain_dir = Path(rain_dir or config.RAIN_OUT)
    runoff_dir = Path(runoff_dir or config.RUNOFF_OUT)
    runs = []
    if not rain_dir.exists():
        return runs
    for meta_path in rain_metadata_files(rain_dir):
        try:
            meta = _load_json(meta_path)
        except (OSError, ValueError) as exc:
            if problems is not None:
                problems.append(f"{meta_path.name}: unreadable metadata ({exc.__class__.__name__})")
            continue
        if not isinstance(meta, dict) or not meta.get("window_local_date") or not meta.get("run_id"):
            continue                               # pre-T11 run (next-24-h window): not usable
        stem = meta_path.stem[len("wb_R_"):]
        rain_tif = meta_path.with_suffix(".tif")
        q_tif = runoff_dir / f"wb_Q_{stem}.tif"
        if not (rain_tif.exists() and q_tif.exists() and q_tif.with_suffix(".json").exists()):
            if problems is not None and manifest_path(rain_tif).exists():     # a PUBLISHED bundle lost a file
                problems.append(f"{stem}: incomplete bundle: a published raster or its metadata is missing")
            continue                               # incomplete run: never used
        try:
            runs.append(_run_from_bundle(rain_tif, q_tif, "discovery"))
        except BundleError as exc:
            if problems is not None:
                problems.append(f"{stem}: {exc}")
    return sorted(runs, key=lambda r: (r.window_local_date, r.init_utc))


def read_pointer(path=None) -> tuple[ForecastRun | None, str | None]:
    """Read the forecast pointer. Returns (run, problem). No pointer file -> (None, None).

    A pointer is used only if the bundle it names passes the shared check (F01) AND its run id and
    day equal those recorded in the raster metadata. Nothing is taken from the pointer alone: a
    missing metadata file makes the pointer invalid (F10.2).
    """
    path = Path(path or config.FORECAST_POINTER)
    try:
        p, paths, problem = load_pointer(path)          # AUD2-F06: one contract for refresh and server
        if p is None:
            return None, problem
        rain, q = paths
        try:
            run = _run_from_bundle(rain, q, "pointer")
        except BundleError as exc:
            return None, f"pointer names an inconsistent forecast: {exc}"
        if run.window_local_date != p["window_local_date"]:
            return None, "pointer date differs from the raster metadata"
        if run.run_id != p["run_id"]:
            return None, "pointer run_id differs from the raster metadata"
        return run, None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"pointer unreadable: {exc.__class__.__name__}"


def available_runs(now=None, rain_dir=None, runoff_dir=None, pointer_path=None) -> dict:
    """Pointer run (if valid) + discovered runs, each with its freshness at time `now`."""
    pointer_run, problem = read_pointer(pointer_path)
    problems: list = []
    runs = discover_runs(rain_dir, runoff_dir, problems)
    if pointer_run is not None:
        runs = [r for r in runs if r.run_id != pointer_run.run_id] + [pointer_run]
    runs = sorted(runs, key=lambda r: (r.window_local_date, r.init_utc))      # F10.3: newest last
    return {"runs": [(r, forecast_freshness(r.rain_meta, now)) for r in runs],
            "pointer_run": pointer_run, "pointer_problem": problem, "skipped_runs": problems}


def run_summary(run: ForecastRun, fresh: dict) -> dict:
    return {"run_id": run.run_id, "forecast_day": run.window_local_date, "model_run_utc": run.init_utc,
            "freshness_status": fresh["status"], "label": fresh["label"], "found_by": run.found_by,
            "published_utc": published_utc(run)[0], "provenance_schema": run.schema}


# ---------------------------------------------------------------------------------------
# Freshness of a forecast (AUD2-F03): reported, never judged by a threshold
def refresh_status_path(pointer_path=None) -> Path:
    """The refresh status file sits next to the pointer (`src.refresh` writes both)."""
    return Path(pointer_path or config.FORECAST_POINTER).with_name(config.FORECAST_STATUS_NAME)


def read_refresh_status(pointer_path=None) -> tuple[dict | None, str | None]:
    """Last refresh attempt / success / provider check written by `src.refresh`. (status, problem)."""
    path = refresh_status_path(pointer_path)
    if not path.exists():
        return None, "no refresh status on this machine (the refresh has not run here)"
    try:
        st = _load_json(path)
    except (OSError, ValueError):
        return None, "refresh status unreadable"
    if not isinstance(st, dict):
        return None, "refresh status is not a JSON object"
    return st, None


def published_utc(run: ForecastRun, pointer: dict | None = None) -> tuple[str | None, str | None]:
    """(time, where it comes from): completion manifest, else the pointer naming this run, else file creation."""
    if run.published_utc:
        return run.published_utc, "completion_manifest"
    if pointer and pointer.get("run_id") == run.run_id and isinstance(pointer.get("published_utc"), str):
        return pointer["published_utc"], "pointer"
    created = run.rain_meta.get("created_utc")
    return (created, "rain_file_created_utc") if isinstance(created, str) else (None, None)


def _hours_between(later: datetime, earlier_utc: str | None):
    try:
        return round((later - parse_utc(earlier_utc)).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        return None


def forecast_freshness_info(run: ForecastRun, fresh: dict, now=None, runs=None, pointer_path=None) -> dict:
    """Facts about how current a forecast run is (no threshold): see module docstring 4b."""
    now = now or datetime.now(timezone.utc)
    runs = runs or []
    pointer = None
    try:
        pointer, _, _ = load_pointer(Path(pointer_path or config.FORECAST_POINTER))
    except OSError:
        pointer = None
    pub, pub_source = published_utc(run, pointer)
    newest = max(runs, key=lambda r: r.init_utc, default=None)
    same_day = [r for r in runs if r.window_local_date == run.window_local_date]
    newest_same_day = max(same_day, key=lambda r: r.init_utc, default=None)
    st, st_problem = read_refresh_status(pointer_path)
    provider = {"latest_run_utc": None, "checked_utc": None, "newer_run_on_provider": None,
                "newer_run_applies_to_this_day": None, "status": "unverified", "note": None}
    if st and st.get("provider_latest_run_utc") and st.get("provider_checked_utc"):
        try:
            newer = parse_utc(st["provider_latest_run_utc"]) > parse_utc(run.init_utc)
            # A newer model run can replace this forecast only for a day that has not started yet
            # (tomorrow or later); it never replaces a historical or already-started day (15 Dec follow-up).
            applies = newer and fresh["status"] in ("tomorrow", "later")
            provider.update(latest_run_utc=st["provider_latest_run_utc"], checked_utc=st["provider_checked_utc"],
                            newer_run_on_provider=newer, newer_run_applies_to_this_day=applies,
                            status="newer_run_on_provider" if newer else "latest_run_at_last_check")
            if newer and not applies:
                provider["note"] = (f"The provider has a newer model run ({st['provider_latest_run_utc']}), but it "
                                    f"cannot replace this forecast: the day {run.window_local_date} has already "
                                    "started or passed.")
        except ValueError:
            pass
    if provider["status"] == "unverified":
        provider["note"] = ("Whether the provider has a newer model run could not be verified"
                            + (f": {st_problem}." if st_problem else ": the refresh has not reached Open-Meteo."))
    elif st and st.get("provider_last_error_utc") and (st.get("provider_last_error_utc") or "") > provider["checked_utc"]:
        provider["note"] = (f"The last provider check ({st['provider_last_error_utc']}) failed; the facts above "
                            f"are from {provider['checked_utc']}.")
    return {"forecast_day": run.window_local_date, "targets_tomorrow": fresh["status"] == "tomorrow",
            "freshness_status": fresh["status"], "model_run_utc": run.init_utc,
            "published_utc": pub, "published_utc_source": pub_source,
            "model_age_hours": _hours_between(now, run.init_utc), "provenance_schema": run.schema,
            "latest_local_validated": ({"run_id": newest.run_id, "model_run_utc": newest.init_utc,
                                        "forecast_day": newest.window_local_date} if newest else None),
            "is_newest_local_run": bool(newest and newest.init_utc == run.init_utc),
            "newer_local_run_for_same_day": bool(newest_same_day and newest_same_day.init_utc > run.init_utc),
            "provider": provider,
            "last_refresh_attempt": (st or {}).get("last_attempt_utc"),
            "last_successful_refresh": (st or {}).get("last_success_utc"),
            "refresh_status": (st or {}).get("last_attempt_status"),
            "refresh_reason": (st or {}).get("last_attempt_reason"),
            "note": "Times are UTC. No freshness threshold is applied; a run for tomorrow is not necessarily the "
                    "newest model run (see provider)."}


def _valid_date(s) -> bool:
    try:
        return isinstance(s, str) and len(s) == 10 and date.fromisoformat(s).isoformat() == s
    except ValueError:
        return False


def select_forecast(forecast_date: str | None = None, run_id: str | None = None, now=None,
                    rain_dir=None, runoff_dir=None, pointer_path=None) -> dict:
    """Choose the forecast run for a request.

    - default (no date, no run id): TOMORROW's forecast only. If none exists -> no_forecast,
      with the latest available run described (never substituted).
    - `forecast_date` (YYYY-MM-DD) or `run_id`: explicit request; an archived run is allowed and
      is labelled as archived.
    - both given: they must name the same run; a run id of another day -> invalid_input (F02).
    Returns {"ok": True, "run", "freshness", "warnings"} or {"ok": False, "code", "details"}.
    """
    if forecast_date is not None and not _valid_date(forecast_date):
        return {"ok": False, "code": "invalid_input",
                "details": {"requested_date": forecast_date, "problem": "forecast_date must be a date YYYY-MM-DD"}}
    if run_id is not None and (not isinstance(run_id, str) or not run_id.strip()):
        return {"ok": False, "code": "invalid_input",
                "details": {"requested_run_id": run_id, "problem": "run_id must be a non-empty text"}}
    av = available_runs(now, rain_dir, runoff_dir, pointer_path)
    warnings = ["forecast_pointer_invalid"] if av["pointer_problem"] else []
    if av["skipped_runs"]:
        warnings.append("forecast_runs_skipped")
    pairs = av["runs"]
    today = forecast_freshness({"window_local_date": "2000-01-01"}, now)["today_local"]
    latest = [run_summary(r, f) for r, f in pairs[-1:]]
    details = {"today_local": today, "latest_available": latest[0] if latest else None,
               "pointer_problem": av["pointer_problem"], "skipped_runs": av["skipped_runs"]}
    if run_id:
        hits = [(r, f) for r, f in pairs if r.run_id == run_id]
        if not hits:
            return {"ok": False, "code": "no_forecast", "details": {**details, "requested_run_id": run_id}}
        r, f = hits[-1]
        if forecast_date and r.window_local_date != forecast_date:
            return {"ok": False, "code": "invalid_input",
                    "details": {**details, "requested_run_id": run_id, "requested_date": forecast_date,
                                "run_forecast_day": r.window_local_date,
                                "problem": "run_id and forecast_date name different days"}}
    elif forecast_date:
        hits = [(r, f) for r, f in pairs if r.window_local_date == forecast_date]
        if not hits:
            return {"ok": False, "code": "no_forecast", "details": {**details, "requested_date": forecast_date}}
        r, f = max(hits, key=lambda rf: (rf[0].found_by == "pointer", rf[0].init_utc))
    else:
        hits = [(r, f) for r, f in pairs if f["status"] == "tomorrow"]
        if not hits:
            return {"ok": False, "code": "no_forecast", "details": {**details, "requested": "tomorrow"}}
        r, f = max(hits, key=lambda rf: (rf[0].found_by == "pointer", rf[0].init_utc))
    if f["status"] != "tomorrow":
        warnings.append("forecast_archived" if f["status"] == "past" else f"forecast_{f['status']}")
    info = forecast_freshness_info(r, f, now, [run for run, _ in pairs], pointer_path)
    if info["provider"]["newer_run_applies_to_this_day"]:    # unverified -> limitation, not a warning
        warnings.append("forecast_newer_model_run_exists")
    if info["newer_local_run_for_same_day"]:
        warnings.append("forecast_newer_local_run_exists")
    return {"ok": True, "run": r, "freshness": f, "warnings": warnings, "freshness_info": info}


_RUN_CACHE: "OrderedDict[tuple, tuple]" = OrderedDict()
_RUN_CACHE_MAX = 4


def run_grids(run: ForecastRun) -> tuple[np.ndarray, np.ndarray]:
    """R and Q rasters of a run, cached by the identity of both files (path, mtime ns, size)."""
    key = run.file_key()
    with _LOCK:
        if key in _RUN_CACHE:
            _RUN_CACHE.move_to_end(key)
            return _RUN_CACHE[key]
    R, r_prof = read_raster(run.rain_path)
    Q, q_prof = read_raster(run.runoff_path)
    assert_on_master_grid(r_prof)
    assert_on_master_grid(q_prof)
    with _LOCK:
        paths = (key[0][0], key[1][0])
        for old in [k for k in _RUN_CACHE if (k[0][0], k[1][0]) == paths]:   # a rewritten file replaces its old copy
            del _RUN_CACHE[old]
        _RUN_CACHE[key] = (R, Q)
        while len(_RUN_CACHE) > _RUN_CACHE_MAX:
            _RUN_CACHE.popitem(last=False)
    return R, Q


@lru_cache(maxsize=8)
def scenario_grids(mm: float) -> tuple[np.ndarray, np.ndarray]:
    """Uniform rain `mm` and its runoff Q (validated `run_uniform`), NaN where S is NoData."""
    g = static_grids()
    Q = run_uniform(mm, g["S"], g["S_profile"])
    R = np.where(np.isfinite(g["S"]), uniform_rain(mm), np.nan)
    return R, Q


def clear_caches() -> None:
    """Forget every cached layer and run (used by tests and after a data refresh)."""
    static_grids.cache_clear()
    governorates.cache_clear()
    schools.cache_clear()
    scenario_grids.cache_clear()
    with _LOCK:
        _RUN_CACHE.clear()


# ---------------------------------------------------------------------------------------
# One rainfall context for every tool (forecast and scenario kept strictly apart)
@dataclass
class RainContext:
    mode: str                      # "forecast" | "scenario"
    R: np.ndarray
    Q: np.ndarray
    simple: dict                   # what the user sees about the rain source
    technical: dict
    warnings: list
    limitations: list
    sources: list


def rain_context(rain_mode: str = "forecast", scenario_mm=None, forecast_date=None, run_id=None,
                 now=None, **paths) -> tuple[RainContext | None, tuple | None]:
    """Resolve the rain input of a tool. Returns (context, None) or (None, (code, en, ar, details))."""
    from mcp_server.responses import source
    if rain_mode not in ("forecast", "scenario"):
        return None, ("invalid_input", f"rain_mode must be 'forecast' or 'scenario', got {rain_mode!r}",
                      "يجب أن يكون نوع المطر 'forecast' (توقع) أو 'scenario' (سيناريو).", None)
    if rain_mode == "scenario":
        if forecast_date or run_id:
            return None, ("invalid_input", "forecast_date / run_id cannot be used in scenario mode",
                          "لا يمكن استخدام تاريخ التوقع في وضع السيناريو.", None)
        try:
            mm = float(scenario_mm)
        except (TypeError, ValueError):
            return None, ("invalid_input", "scenario mode needs scenario_mm (a number of millimetres)",
                          "وضع السيناريو يحتاج كمية مطر بالمليمتر.", None)
        if not (0.0 <= mm <= SCENARIO_MAX_MM) or np.isnan(mm):
            return None, ("invalid_input", f"scenario_mm must be between 0 and {SCENARIO_MAX_MM:g} mm "
                          "(input check only, not a hazard threshold)",
                          f"يجب أن تكون كمية المطر بين 0 و{SCENARIO_MAX_MM:g} مم.", None)
        R, Q = scenario_grids(mm)
        return RainContext("scenario", R, Q,
                           {"mode": "scenario", "rain_mm": mm, "is_forecast": False,
                            "label_en": f"Hypothetical scenario: {mm:g} mm of rain on every cell (not a forecast)",
                            "label_ar": f"سيناريو افتراضي: {mm:g} مم من المطر على كل الخلايا (ليس توقعًا)"},
                           {"mode": "scenario", "scenario_mm": mm, "method": "uniform rain, Q = scs_runoff(R, S)"},
                           [], ["scenario_hypothetical"], [source("scs_cn")]), None
    if scenario_mm is not None:
        return None, ("invalid_input", "scenario_mm is only used with rain_mode='scenario'",
                      "كمية السيناريو تُستخدم فقط مع وضع السيناريو.", None)
    sel = select_forecast(forecast_date, run_id, now, **paths)
    if not sel["ok"] and sel["code"] == "invalid_input":
        d = sel["details"]
        return None, ("invalid_input", f"Invalid forecast request: {d.get('problem')}.",
                      "طلب التوقع غير صحيح: التاريخ ومعرّف التشغيل غير متوافقين أو غير صالحين.", d)
    if not sel["ok"]:
        d = sel["details"]
        latest = d.get("latest_available")
        hint_en = (f" The latest available forecast is for {latest['forecast_day']} ({latest['label']})."
                   if latest else " No forecast run is available on this machine.")
        hint_ar = (f" آخر توقع متوفر هو ليوم {latest['forecast_day']}." if latest else " لا يوجد أي توقع متوفر.")
        if d.get("requested_run_id"):          # the run id was not found (the date was not checked)
            return None, ("no_forecast", f"No forecast run with run_id {d['requested_run_id']!r} is available." + hint_en,
                          "لا يوجد تشغيل توقع بهذا المعرّف." + hint_ar, d)
        what = forecast_date or "tomorrow"
        return None, ("no_forecast", f"No forecast is available for {what}." + hint_en,
                      "لا يتوفر توقع للمطر لليوم المطلوب." + hint_ar, d)
    run, fresh, info = sel["run"], sel["freshness"], sel["freshness_info"]
    R, Q = run_grids(run)
    lims = (["rain_9km", "no_intensity", "single_run"] + (["archived_forecast"] if fresh["status"] == "past" else [])
            + (["provider_run_unverified"] if info["provider"]["status"] == "unverified" else []))
    return RainContext("forecast", R, Q,
                       {"mode": "forecast", "is_forecast": True, "forecast_day": run.window_local_date,
                        "is_tomorrow": fresh["is_current"], "freshness_status": fresh["status"],
                        "model_run_utc": run.init_utc, "model_age_hours": info["model_age_hours"],
                        "provider_check": info["provider"]["status"],
                        "label_en": fresh["label"],
                        "label_ar": _freshness_ar(fresh["status"], run.window_local_date)},
                       {"mode": "forecast", "run_id": run.run_id, "model": run.rain_meta.get("model"),
                        "model_run_utc": run.init_utc,
                        "window_start_utc": run.rain_meta.get("window_start_utc"),
                        "window_end_utc": run.rain_meta.get("window_end_utc"),
                        "window_hours": run.rain_meta.get("window_hours"),
                        "timezone": run.rain_meta.get("timezone", config.RAIN_TIMEZONE),
                        "today_local": fresh["today_local"], "found_by": run.found_by,
                        "rain_raster": Path(run.rain_path).name, "runoff_raster": Path(run.runoff_path).name,
                        "forecast_freshness": info},
                       sel["warnings"], lims,
                       [source("forecast", run.init_utc), source("scs_cn")]), None


def _freshness_ar(status: str, day: str) -> str:
    return {"tomorrow": f"توقع الغد ({day})",
            "today": f"توقع لليوم ({day})، صدر قبل بداية اليوم",
            "past": f"توقع مؤرشف ليوم {day} (ليس حاليًا)",
            "later": f"توقع ليوم {day}، بعد الغد"}.get(status, f"توقع ليوم {day}")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
