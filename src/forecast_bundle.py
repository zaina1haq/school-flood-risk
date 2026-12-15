"""One check that a rainfall raster R and a runoff raster Q belong together (finding F01, 15 Dec),
plus mandatory provenance (AUD2-F05), completion manifests (AUD2-F04) and the pointer contract
(AUD2-F06), 15 Dec.

Why this module exists
----------------------
A forecast "bundle" is R (forecast rain of one local day) + Q (runoff computed from exactly that R)
+ their `.json` metadata. If R of one day were paired with Q of another day, every school value
would silently mix two forecasts. The MCP server (`mcp_server.data`), the school screening
(`src.schools.screening_for_run`) and the automatic refresh (Step 8.2) must therefore use the SAME
check, so this file is the only place where the rule is written.

The rule (no science is changed here; it only refuses inconsistent or incomplete files)
--------------------------------------------------------------------------------------
1. Both rasters lie exactly on the master grid (size, transform, CRS; `src.grid`, T8). A raster in
   another real CRS is refused, not relabelled (F10.6).
2. Forecast bundle (`wb_R_*` / `wb_Q_*`), two metadata versions (explicit compatibility policy):
   - bundle_schema 2 (every bundle written by `src.refresh` from 15 Dec): R and Q BOTH declare
     `bundle_schema: 2` and BOTH carry every field of PROVENANCE_KEYS, well formed (UTC times,
     ISO day, whole hours 23-25, a real time zone) and equal in R and Q; Q's `R_source` names the R
     file; R names its archived download (`archive_run`); model and time zone are the project's
     (ECMWF IFS, Asia/Hebron). Nothing missing is reconstructed.
   - legacy (no `bundle_schema`; the runs of 11-14 Dec): accepted ONLY for model runs before
     LEGACY_CUTOFF_UTC, so a new bundle cannot avoid the strict rule by omitting the field. R must
     carry every PROVENANCE_KEYS field; Q must carry LEGACY_Q_REQUIRED (the 12 and 13 Dec Q files
     were written without run_id and time zone, which they cannot gain afterwards). Fields present
     in both must be equal.
   - both versions: the window is coherent (end - start = window_hours; the window starts at local
     midnight of window_local_date; the model run is not later than the window start).
3. Scenario bundle (`TEST_wb_R_<x>` / `TEST_wb_Q_<x>`, hypothetical uniform rain): the two names
   carry the same scenario `<x>`; if Q records `R_source`, it must name the R file.
4. Completion (AUD2-F04): a bundle_schema-2 bundle is PUBLISHED only when its completion manifest
   `wb_R_<stem>.bundle.json` exists, names this R and Q, and every file it lists (R, Q, metadata,
   point files, school screening, archived download) still has its recorded size and SHA-256. The
   refresh writes the manifest LAST (temporary file + rename): before that moment the new files
   are invisible to readers (`validate_published`). Legacy bundles have no manifest (policy above).
5. Pointer (AUD2-F06): `load_pointer` is the one reader of `forecast_latest.json` for the refresh
   and the MCP server: wrong JSON, a JSON that is not an object, missing or non-text fields, an
   invalid day, and paths that are empty or do not name existing wb_R_/wb_Q_ GeoTIFFs (relative paths are
   read from the pointer folder; absolute paths stay accepted for compatibility)
   are reported as a problem, never raised.

`validate_bundle` returns what it checked, plus a file identity (path, modification time in ns,
size) that callers use as a cache key, so a rewritten file is never served from an old cache.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from src.grid import assert_on_master_grid, raster_profile

PROVENANCE_KEYS = ("run_id", "model", "init_utc", "window_local_date", "window_start_utc",
                   "window_end_utc", "window_hours", "timezone")
BUNDLE_SCHEMA = 2
LEGACY_SCHEMA = "legacy-1"
LEGACY_CUTOFF_UTC = "2026-12-15T00:00Z"     # schema-less bundles only for model runs before this time
LEGACY_Q_REQUIRED = ("R_source", "model", "init_utc", "window_local_date", "window_start_utc",
                     "window_end_utc", "window_hours")
MANIFEST_SUFFIX = ".bundle.json"
POINTER_KEYS = ("run_id", "window_local_date", "rain_raster", "runoff_raster")
REQUIRED_ROLES = ("rain_raster", "rain_metadata", "runoff_raster", "runoff_metadata")


class BundleError(ValueError):
    """R and Q do not form one consistent, complete forecast or scenario."""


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


# ------------------------------------------------------------------------- provenance (AUD2-F05)
def parse_utc(value) -> datetime:
    """'2026-12-14T12:00Z' or '2026-12-14T12:00:00Z' -> aware datetime. Raises ValueError."""
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError("not a UTC time ending in Z")
    return datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)


def _check_field(key: str, value, name: str) -> None:
    bad = f"{name}: {key} is malformed ({value!r})"
    if key in ("run_id", "model", "timezone", "R_source", "archive_run"):
        if not isinstance(value, str) or not value.strip():
            raise BundleError(bad)
        if key == "timezone":
            from zoneinfo import ZoneInfo
            try:
                ZoneInfo(value)
            except Exception:
                raise BundleError(bad) from None
    elif key in ("init_utc", "window_start_utc", "window_end_utc"):
        try:
            parse_utc(value)
        except ValueError:
            raise BundleError(bad) from None
    elif key == "window_local_date":
        try:
            if not (isinstance(value, str) and date.fromisoformat(value).isoformat() == value):
                raise ValueError
        except ValueError:
            raise BundleError(bad) from None
    elif key == "window_hours":
        if isinstance(value, bool) or not isinstance(value, int) or not 23 <= value <= 25:
            raise BundleError(bad)


def _require(meta: dict, keys, name: str) -> None:
    missing = [k for k in keys if k not in meta or meta[k] in (None, "")]
    if missing:
        raise BundleError(f"{name}: metadata misses required provenance fields {missing}")
    for k in keys:
        _check_field(k, meta[k], name)


def _check_window(meta: dict, name: str) -> None:
    from zoneinfo import ZoneInfo
    start, end, init = (parse_utc(meta[k]) for k in ("window_start_utc", "window_end_utc", "init_utc"))
    if end - start != timedelta(hours=meta["window_hours"]):
        raise BundleError(f"{name}: window_start_utc..window_end_utc is not window_hours ({meta['window_hours']} h)")
    local = start.astimezone(ZoneInfo(meta["timezone"]))
    if local.date().isoformat() != meta["window_local_date"] or (local.hour, local.minute) != (0, 0):
        raise BundleError(f"{name}: the window does not start at local midnight of {meta['window_local_date']}")
    if init > start:
        raise BundleError(f"{name}: the model run ({meta['init_utc']}) is later than the window start")


def schema_of(r_meta: dict, q_meta: dict, r_name: str, q_name: str):
    sr, sq = r_meta.get("bundle_schema"), q_meta.get("bundle_schema")
    if sr is None and sq is None:
        return LEGACY_SCHEMA
    if sr != BUNDLE_SCHEMA or sq != BUNDLE_SCHEMA:
        raise BundleError(f"bundle_schema must be {BUNDLE_SCHEMA} in both {r_name} and {q_name} "
                          f"(found {sr!r} / {sq!r})")
    return BUNDLE_SCHEMA


def check_provenance(r_meta: dict, q_meta: dict, r_name: str, q_name: str) -> object:
    """Mandatory provenance of a forecast bundle (rules 2 of the module docstring). Returns the schema."""
    from src import config
    schema = schema_of(r_meta, q_meta, r_name, q_name)
    _require(r_meta, PROVENANCE_KEYS, r_name)
    if schema == BUNDLE_SCHEMA:
        _require(q_meta, PROVENANCE_KEYS + ("R_source",), q_name)
        _require(r_meta, ("archive_run",), r_name)
        if r_meta["model"] != config.RAIN_MODEL or r_meta["timezone"] != config.RAIN_TIMEZONE:
            raise BundleError(f"{r_name}: model/time zone {r_meta['model']}/{r_meta['timezone']} are not the "
                              f"project's forecast source {config.RAIN_MODEL}/{config.RAIN_TIMEZONE}")
    else:
        if parse_utc(r_meta["init_utc"]) >= parse_utc(LEGACY_CUTOFF_UTC):
            raise BundleError(f"{r_name}: no bundle_schema, but model runs from {LEGACY_CUTOFF_UTC} on must be "
                              f"written with bundle_schema {BUNDLE_SCHEMA} (legacy files are only the earlier runs)")
        _require(q_meta, LEGACY_Q_REQUIRED, q_name)
        for k in ("run_id", "timezone"):
            if k in q_meta:
                _check_field(k, q_meta[k], q_name)
    for k in PROVENANCE_KEYS:
        if k in r_meta and k in q_meta and str(r_meta[k]) != str(q_meta[k]):
            raise BundleError(f"R and Q disagree on {k}: {r_meta[k]!r} vs {q_meta[k]!r}")
    _check_window(r_meta, r_name)
    return schema


def validate_bundle(r_path, q_path) -> dict:
    """Check that R and Q belong together (rules 1-3). Raises BundleError. Completion: `validate_published`."""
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
    schema = None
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
        schema = check_provenance(r_meta, q_meta, r_path.name, q_path.name)
        day = r_meta["window_local_date"]
    return {"kind": kind, "window_local_date": day, "schema": schema,
            "run_id": (r_meta or {}).get("run_id"), "init_utc": (r_meta or {}).get("init_utc"),
            "model": (r_meta or {}).get("model"), "r_meta": r_meta or {}, "q_meta": q_meta or {},
            "identity": (file_identity(r_path), file_identity(q_path))}


# ------------------------------------------------------------------------- completion (AUD2-F04)
_SHA_CACHE: dict = {}
_SHA_LOCK = threading.Lock()


def sha256_file(path) -> str:
    """SHA-256 of a file, cached by its identity (a rewritten file is hashed again)."""
    key = file_identity(path)
    with _SHA_LOCK:
        if key in _SHA_CACHE:
            return _SHA_CACHE[key]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    with _SHA_LOCK:
        if len(_SHA_CACHE) > 256:
            _SHA_CACHE.clear()
        _SHA_CACHE[key] = h.hexdigest()
    return _SHA_CACHE[key]


def manifest_path(r_tif) -> Path:
    r = Path(r_tif)
    return r.with_name(r.stem + MANIFEST_SUFFIX)


def is_rain_metadata(p: Path) -> bool:
    """A wb_R_<stem>.json of a rain raster (not a point-id file and not a completion manifest)."""
    n = Path(p).name
    return (n.startswith("wb_R_") and n.endswith(".json") and not n.endswith("_pointid.json")
            and not n.endswith(MANIFEST_SUFFIX))


def rain_metadata_files(rain_dir) -> list[Path]:
    rain_dir = Path(rain_dir)
    return sorted(p for p in rain_dir.glob("wb_R_*.json") if is_rain_metadata(p)) if rain_dir.exists() else []


def _rel(path, base) -> str:
    return Path(os.path.relpath(Path(path), Path(base))).as_posix()


def write_completion(r_tif, files: dict, dirs: dict, info: dict) -> dict:
    """Write the completion manifest LAST, atomically (temporary file + os.replace). Returns its body.

    files: role -> file path (must include REQUIRED_ROLES); dirs: role -> folder (the archived run,
    recorded with the SHA-256 of its manifest.json); info: run_id, init_utc, window_local_date, model.
    """
    mp = manifest_path(r_tif)
    base = mp.parent
    body = {"bundle_schema": BUNDLE_SCHEMA, "status": "complete", **info,
            "published_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": {role: {"path": _rel(p, base), "size": Path(p).stat().st_size, "sha256": sha256_file(p)}
                      for role, p in files.items()},
            "dirs": {role: {"path": _rel(d, base), "manifest_sha256": sha256_file(Path(d) / "manifest.json")}
                     for role, d in dirs.items()},
            "note": "written last by src.refresh; a bundle_schema-2 forecast without this file is incomplete"}
    tmp = mp.with_name(f".{mp.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(body, indent=2), encoding="utf-8")
    os.replace(tmp, mp)
    return body


def check_completion(r_tif, q_tif, bundle: dict) -> dict:
    """The completion manifest of a bundle_schema-2 bundle (rule 4). Raises BundleError if incomplete."""
    mp = manifest_path(r_tif)
    if not mp.exists():
        raise BundleError(f"incomplete bundle: completion manifest {mp.name} missing (publication not finished)")
    try:
        m = json.loads(mp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise BundleError(f"incomplete bundle: completion manifest {mp.name} unreadable") from None
    if not isinstance(m, dict) or m.get("bundle_schema") != BUNDLE_SCHEMA or m.get("status") != "complete":
        raise BundleError(f"incomplete bundle: {mp.name} is not a complete bundle_schema-{BUNDLE_SCHEMA} manifest")
    for k in ("run_id", "init_utc", "window_local_date", "model"):
        if m.get(k) != bundle["r_meta"].get(k):
            raise BundleError(f"incomplete bundle: {mp.name} {k} {m.get(k)!r} differs from the metadata")
    files, dirs = m.get("files"), m.get("dirs", {})
    if not isinstance(files, dict) or not isinstance(dirs, dict) or any(r not in files for r in REQUIRED_ROLES):
        raise BundleError(f"incomplete bundle: {mp.name} does not list {list(REQUIRED_ROLES)}")
    base = mp.parent
    expect = {"rain_raster": Path(r_tif), "runoff_raster": Path(q_tif),
              "rain_metadata": Path(r_tif).with_suffix(".json"), "runoff_metadata": Path(q_tif).with_suffix(".json")}
    for role, entry in files.items():
        try:
            p = (base / entry["path"]).resolve()
            if role in expect and p != expect[role].resolve():
                raise BundleError(f"incomplete bundle: {mp.name} {role} names another file")
            if not p.is_file() or p.stat().st_size != entry["size"] or sha256_file(p) != entry["sha256"]:
                raise BundleError(f"incomplete bundle: {role} ({Path(entry['path']).name}) missing or changed "
                                  "since publication")
        except (KeyError, TypeError, OSError):
            raise BundleError(f"incomplete bundle: {mp.name} entry {role} is malformed or unreadable") from None
    for role, entry in dirs.items():
        try:
            mf = (base / entry["path"]).resolve() / "manifest.json"
            if not mf.is_file() or sha256_file(mf) != entry["manifest_sha256"]:
                raise BundleError(f"incomplete bundle: archived download ({role}) missing or changed")
        except (KeyError, TypeError, OSError):
            raise BundleError(f"incomplete bundle: {mp.name} entry {role} is malformed or unreadable") from None
    return m


def validate_published(r_path, q_path) -> dict:
    """validate_bundle + completion (rule 4) for bundle_schema 2: what readers and `up_to_date` must use."""
    b = validate_bundle(r_path, q_path)
    b["completion"] = None
    if b["schema"] == BUNDLE_SCHEMA:
        b["completion"] = check_completion(r_path, q_path, b)
    return b


# ------------------------------------------------------------------------- pointer (AUD2-F06)
def load_pointer(path) -> tuple[dict | None, tuple[Path, Path] | None, str | None]:
    """(pointer body, (R path, Q path), problem). No file -> (None, None, None). Never raises for bad content."""
    path = Path(path)
    if not path.exists():
        return None, None, None
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, None, f"pointer unreadable or not valid JSON ({exc.__class__.__name__})"
    if not isinstance(p, dict):
        return None, None, f"pointer is not a JSON object (found {type(p).__name__})"
    missing = [k for k in POINTER_KEYS if not p.get(k)]
    if missing:
        return None, None, f"pointer misses {missing}"
    wrong = [k for k in POINTER_KEYS if not isinstance(p[k], str)]
    if wrong:
        return None, None, f"pointer fields {wrong} are not text"
    try:
        if date.fromisoformat(p["window_local_date"]).isoformat() != p["window_local_date"]:
            raise ValueError
    except ValueError:
        return None, None, "pointer window_local_date is not a date YYYY-MM-DD"
    paths = []
    for key, prefix in (("rain_raster", "wb_R_"), ("runoff_raster", "wb_Q_")):
        if "\x00" in p[key] or not p[key].strip():
            return None, None, f"pointer {key} is not a usable path"
        q = Path(p[key])
        if not (q.name.startswith(prefix) and q.suffix == ".tif"):
            return None, None, f"pointer {key} must name a {prefix}*.tif raster"
        paths.append(q if q.is_absolute() else path.parent / q)       # relative = to the pointer folder
    if not (paths[0].exists() and paths[1].exists()):
        return None, None, "pointer names files that do not exist"
    return p, (paths[0], paths[1]), None
