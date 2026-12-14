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
4. Caches the rasters of a run by (run id, file modification times). When the pointer changes
   or a file is rewritten, the key changes and the new data is loaded (cache invalidation).
5. Builds hypothetical uniform-rain scenarios with the validated `run_uniform` (cached per mm).

Nothing here computes new science: Q of a forecast is read from its validated raster, Q of a
scenario comes from `src.runoff.run_uniform` (= `scs_runoff`), classes from `src.fhi.classify_fhi`.
"""
from __future__ import annotations

import json
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np

from src import config
from src.fhi import classify_fhi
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
        raise DataUnavailable(f"missing dataset: {path}")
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

    def file_key(self) -> tuple:
        return (self.run_id, os.path.getmtime(self.rain_path), os.path.getmtime(self.runoff_path))


def _load_json(p: Path) -> dict:
    return json.loads(Path(p).read_text(encoding="utf-8"))


def discover_runs(rain_dir=None, runoff_dir=None) -> list[ForecastRun]:
    """All complete forecast runs on disk (rain + runoff raster + metadata, with a local day).

    Sorted oldest -> newest by (forecast day, model run time).
    """
    rain_dir = Path(rain_dir or config.RAIN_OUT)
    runoff_dir = Path(runoff_dir or config.RUNOFF_OUT)
    runs = []
    if not rain_dir.exists():
        return runs
    for meta_path in sorted(rain_dir.glob("wb_R_*.json")):
        if meta_path.stem.endswith("_pointid"):
            continue
        meta = _load_json(meta_path)
        if not meta.get("window_local_date") or not meta.get("run_id"):
            continue                               # pre-T11 run (next-24-h window): not usable
        stem = meta_path.stem[len("wb_R_"):]
        rain_tif = meta_path.with_suffix(".tif")
        q_meta_path = runoff_dir / f"wb_Q_{stem}.json"
        q_tif = q_meta_path.with_suffix(".tif")
        if not (rain_tif.exists() and q_tif.exists() and q_meta_path.exists()):
            continue                               # incomplete run: never used
        runs.append(ForecastRun(meta["run_id"], meta["window_local_date"], meta.get("init_utc", ""),
                                str(rain_tif), str(q_tif), meta, _load_json(q_meta_path)))
    return sorted(runs, key=lambda r: (r.window_local_date, r.init_utc))


POINTER_KEYS = ("run_id", "window_local_date", "rain_raster", "runoff_raster")


def read_pointer(path=None) -> tuple[ForecastRun | None, str | None]:
    """Read the forecast pointer. Returns (run, problem). No pointer file -> (None, None).

    A pointer that is unreadable, incomplete or names missing files is NOT used; the problem is
    returned so the tool can report it as a warning (`forecast_pointer_invalid`).
    """
    path = Path(path or config.FORECAST_POINTER)
    if not path.exists():
        return None, None
    try:
        p = _load_json(path)
        missing = [k for k in POINTER_KEYS if not p.get(k)]
        if missing:
            return None, f"pointer misses {missing}"
        base = path.parent
        rain = Path(p["rain_raster"]) if Path(p["rain_raster"]).is_absolute() else base / p["rain_raster"]
        q = Path(p["runoff_raster"]) if Path(p["runoff_raster"]).is_absolute() else base / p["runoff_raster"]
        if not (rain.exists() and q.exists()):
            return None, "pointer names files that do not exist"
        rmeta = _load_json(rain.with_suffix(".json")) if rain.with_suffix(".json").exists() else {}
        qmeta = _load_json(q.with_suffix(".json")) if q.with_suffix(".json").exists() else {}
        if rmeta.get("window_local_date") and rmeta["window_local_date"] != p["window_local_date"]:
            return None, "pointer date differs from the raster metadata"
        rmeta = {**rmeta, "window_local_date": p["window_local_date"], "run_id": p["run_id"]}
        return ForecastRun(p["run_id"], p["window_local_date"], p.get("init_utc", rmeta.get("init_utc", "")),
                           str(rain), str(q), rmeta, qmeta, found_by="pointer"), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"pointer unreadable: {exc}"


def available_runs(now=None, rain_dir=None, runoff_dir=None, pointer_path=None) -> dict:
    """Pointer run (if valid) + discovered runs, each with its freshness at time `now`."""
    pointer_run, problem = read_pointer(pointer_path)
    runs = discover_runs(rain_dir, runoff_dir)
    if pointer_run is not None:
        runs = [r for r in runs if r.run_id != pointer_run.run_id] + [pointer_run]
    return {"runs": [(r, forecast_freshness(r.rain_meta, now)) for r in runs],
            "pointer_run": pointer_run, "pointer_problem": problem}


def run_summary(run: ForecastRun, fresh: dict) -> dict:
    return {"run_id": run.run_id, "forecast_day": run.window_local_date, "model_run_utc": run.init_utc,
            "freshness_status": fresh["status"], "label": fresh["label"], "found_by": run.found_by}


def select_forecast(forecast_date: str | None = None, run_id: str | None = None, now=None,
                    rain_dir=None, runoff_dir=None, pointer_path=None) -> dict:
    """Choose the forecast run for a request.

    - default (no date, no run id): TOMORROW's forecast only. If none exists -> no_forecast,
      with the latest available run described (never substituted).
    - `forecast_date` (YYYY-MM-DD) or `run_id`: explicit request; an archived run is allowed and
      is labelled as archived.
    Returns {"ok": True, "run", "freshness", "warnings"} or {"ok": False, "code", "details"}.
    """
    av = available_runs(now, rain_dir, runoff_dir, pointer_path)
    warnings = ["forecast_pointer_invalid"] if av["pointer_problem"] else []
    pairs = av["runs"]
    today = forecast_freshness({"window_local_date": "2000-01-01"}, now)["today_local"]
    latest = [run_summary(r, f) for r, f in pairs[-1:]]
    details = {"today_local": today, "latest_available": latest[0] if latest else None,
               "pointer_problem": av["pointer_problem"]}
    if run_id:
        hits = [(r, f) for r, f in pairs if r.run_id == run_id]
        if not hits:
            return {"ok": False, "code": "no_forecast", "details": {**details, "requested_run_id": run_id}}
        r, f = hits[-1]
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
    return {"ok": True, "run": r, "freshness": f, "warnings": warnings}


_RUN_CACHE: "OrderedDict[tuple, tuple]" = OrderedDict()
_RUN_CACHE_MAX = 4


def run_grids(run: ForecastRun) -> tuple[np.ndarray, np.ndarray]:
    """R and Q rasters of a run, cached by (run id, file modification times)."""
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
        for old in [k for k in _RUN_CACHE if k[0] == run.run_id]:   # a rewritten file replaces its old copy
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
    if not sel["ok"]:
        d = sel["details"]
        latest = d.get("latest_available")
        hint_en = (f" The latest available forecast is for {latest['forecast_day']} ({latest['label']})."
                   if latest else " No forecast run is available on this machine.")
        hint_ar = (f" آخر توقع متوفر هو ليوم {latest['forecast_day']}." if latest else " لا يوجد أي توقع متوفر.")
        what = forecast_date or run_id or "tomorrow"
        return None, ("no_forecast", f"No forecast is available for {what}." + hint_en,
                      "لا يتوفر توقع للمطر لليوم المطلوب." + hint_ar, d)
    run, fresh = sel["run"], sel["freshness"]
    R, Q = run_grids(run)
    lims = ["rain_9km", "no_intensity", "single_run"] + (["archived_forecast"] if fresh["status"] == "past" else [])
    return RainContext("forecast", R, Q,
                       {"mode": "forecast", "is_forecast": True, "forecast_day": run.window_local_date,
                        "is_tomorrow": fresh["is_current"], "freshness_status": fresh["status"],
                        "label_en": fresh["label"],
                        "label_ar": _freshness_ar(fresh["status"], run.window_local_date)},
                       {"mode": "forecast", "run_id": run.run_id, "model": run.rain_meta.get("model"),
                        "model_run_utc": run.init_utc,
                        "window_start_utc": run.rain_meta.get("window_start_utc"),
                        "window_end_utc": run.rain_meta.get("window_end_utc"),
                        "window_hours": run.rain_meta.get("window_hours"),
                        "timezone": run.rain_meta.get("timezone", config.RAIN_TIMEZONE),
                        "today_local": fresh["today_local"], "found_by": run.found_by,
                        "rain_raster": Path(run.rain_path).name, "runoff_raster": Path(run.runoff_path).name},
                       sel["warnings"], lims,
                       [source("forecast", run.init_utc), source("scs_cn")]), None


def _freshness_ar(status: str, day: str) -> str:
    return {"tomorrow": f"توقع الغد ({day})",
            "today": f"توقع لليوم ({day})، صدر قبل بداية اليوم",
            "past": f"توقع مؤرشف ليوم {day} (ليس حاليًا)",
            "later": f"توقع ليوم {day}، بعد الغد"}.get(status, f"توقع ليوم {day}")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)
