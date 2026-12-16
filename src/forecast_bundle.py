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
   - both versions: the window is EXACTLY the local calendar day window_local_date in the declared
     time zone: start = its local 00:00 and end = the next local 00:00, both converted to UTC with
     `src.rain.local_day_window` (23 h / 25 h only on real daylight-saving change days; AUD3-F01,
     15 Dec); window_hours = end - start; the model run is not later than the window start.
3. Scenario bundle (`TEST_wb_R_<x>` / `TEST_wb_Q_<x>`, hypothetical uniform rain): the two names
   carry the same scenario `<x>`; if Q records `R_source`, it must name the R file.
4. Completion (AUD2-F04; contract tightened by AUD3-F02, 15 Dec): a bundle_schema-2 bundle is
   PUBLISHED only when its completion manifest `wb_R_<stem>.bundle.json` exists and
   - is one JSON object without duplicate keys, `bundle_schema` 2, `status` "complete", the same
     run_id / init_utc / window_local_date / model as the metadata, and a boolean `screening`;
   - lists every role of REQUIRED_ROLES (4 core R/Q roles + 3 point roles), no unknown role, and
     BOTH screening roles when `screening` is true (neither when false);
   - gives every file as a safe relative path (no absolute path, drive or NUL) with the file name
     that role must have, an integer size and a 64-hex SHA-256; no two roles name the same file;
   - has exactly one folder entry, `archive_run`, naming the archived download of R's metadata,
     with the SHA-256 of its manifest.json; that folder still holds every raw batch it declares;
   - and every listed file still has its recorded size and SHA-256.
   The refresh writes the manifest LAST (temporary file + rename): before that moment the new files
   are invisible to readers (`validate_published`). Legacy bundles have no manifest (policy above).
   `completion_state` reports per-role damage for the refresh's recovery (AUD3-F03); readers only
   ever use the strict all-or-nothing `check_completion`.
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
CORE_ROLES = ("rain_raster", "rain_metadata", "runoff_raster", "runoff_metadata")
POINT_ROLES = ("rain_pointid_metadata", "rain_pointid_raster", "rain_points")
SCREENING_ROLES = ("screening_csv", "screening_gpkg")
REQUIRED_ROLES = CORE_ROLES + POINT_ROLES            # every schema-2 completion manifest (AUD3-F02)
KNOWN_ROLES = REQUIRED_ROLES + SCREENING_ROLES
REQUIRED_DIRS = ("archive_run",)
_HEX = set("0123456789abcdef")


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


def expected_window(day: str, tz_name: str) -> tuple[datetime, datetime]:
    """The exact UTC (start, end) of local calendar day `day` in zone `tz_name` (src.rain.local_day_window)."""
    from zoneinfo import ZoneInfo
    from src.rain import local_day_window
    return local_day_window(date.fromisoformat(day), ZoneInfo(tz_name))


def _check_window(meta: dict, name: str) -> None:
    """AUD3-F01: start AND end must be the local day's own boundaries, not only consistent with each other."""
    start, end, init = (parse_utc(meta[k]) for k in ("window_start_utc", "window_end_utc", "init_utc"))
    day = meta["window_local_date"]
    exp_start, exp_end = expected_window(day, meta["timezone"])
    if start != exp_start:
        raise BundleError(f"{name}: the window does not start at local midnight of {day} "
                          f"({meta['window_start_utc']} instead of {exp_start:%Y-%m-%dT%H:%MZ})")
    if end != exp_end:
        raise BundleError(f"{name}: the window does not end at the next local midnight after {day} "
                          f"({meta['window_end_utc']} instead of {exp_end:%Y-%m-%dT%H:%MZ})")
    hours = (exp_end - exp_start) / timedelta(hours=1)
    if meta["window_hours"] != hours:
        raise BundleError(f"{name}: window_hours {meta['window_hours']} is not the length of local day {day} "
                          f"({hours:g} h)")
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
        except OSError as exc:              # rasterio's RasterioIOError: a damaged / non-GeoTIFF file (AUD3-F03)
            raise BundleError(f"{p.name}: unreadable as a raster ({exc.__class__.__name__})") from None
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


def role_file_name(r_tif, role: str) -> str:
    """The only file name role `role` may have in the bundle of R raster `r_tif` (same names as src.refresh)."""
    r_stem = Path(r_tif).stem
    run = r_stem[len("wb_R_"):]
    return {"rain_raster": f"{r_stem}.tif", "rain_metadata": f"{r_stem}.json",
            "runoff_raster": f"wb_Q_{run}.tif", "runoff_metadata": f"wb_Q_{run}.json",
            "rain_pointid_metadata": f"{r_stem}_pointid.json", "rain_pointid_raster": f"{r_stem}_pointid.tif",
            "rain_points": f"{r_stem}_points.csv",
            "screening_csv": f"school_screening_nablus_{run}.csv",
            "screening_gpkg": f"school_screening_nablus_{run}.gpkg"}[role]


def write_completion(r_tif, files: dict, dirs: dict, info: dict) -> dict:
    """Write the completion manifest LAST, atomically (temporary file + os.replace). Returns its body.

    files: role -> file path (must include REQUIRED_ROLES, and both SCREENING_ROLES exactly when
    info["screening"] is true); dirs: {"archive_run": folder} (recorded with the SHA-256 of its
    manifest.json); info: run_id, init_utc, window_local_date, model, screening (+ optional notes).
    The writer refuses to produce a manifest that `check_completion` would refuse (AUD3-F02).
    """
    missing = [r for r in REQUIRED_ROLES if r not in files]
    unknown = [r for r in files if r not in KNOWN_ROLES] + [d for d in dirs if d not in REQUIRED_DIRS]
    screening = info.get("screening")
    if (missing or unknown or set(dirs) != set(REQUIRED_DIRS) or not isinstance(screening, bool)
            or any((r in files) != screening for r in SCREENING_ROLES)):
        raise BundleError(f"refusing to write an incomplete completion manifest (missing {missing}, unknown "
                          f"{unknown}, dirs {sorted(dirs)}, screening {screening!r} vs roles "
                          f"{[r for r in SCREENING_ROLES if r in files]})")
    mp = manifest_path(r_tif)
    base = mp.parent
    body = {"bundle_schema": BUNDLE_SCHEMA, "status": "complete", **info,
            "published_utc": info.get("published_utc") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": {role: {"path": _rel(p, base), "size": Path(p).stat().st_size, "sha256": sha256_file(p)}
                      for role, p in files.items()},
            "dirs": {role: {"path": _rel(d, base), "manifest_sha256": sha256_file(Path(d) / "manifest.json")}
                     for role, d in dirs.items()},
            "note": "written last by src.refresh; a bundle_schema-2 forecast without this file is incomplete"}
    tmp = mp.with_name(f".{mp.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(body, indent=2), encoding="utf-8")
    os.replace(tmp, mp)
    return body


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key {k!r}")
        out[k] = v
    return out


def _safe_rel(value) -> bool:
    """A relative path written by `_rel`: text, '/'-separated, no drive, no absolute path, no NUL."""
    return (isinstance(value, str) and value.strip() != "" and "\x00" not in value and "\\" not in value
            and not value.startswith("/") and ":" not in value and not Path(value).is_absolute())


def _sha_ok(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and set(value) <= _HEX


def read_manifest(r_tif, identity: dict | None = None) -> dict:
    """The completion manifest of R raster `r_tif`, structurally checked (rule 4). Raises BundleError.

    `identity` (run_id, init_utc, window_local_date, model, archive_run) is compared when given; the
    readers pass R's metadata, the refresh's recovery passes the archived download's manifest."""
    mp = manifest_path(r_tif)
    if not mp.exists():
        raise BundleError(f"incomplete bundle: completion manifest {mp.name} missing (publication not finished)")
    try:
        m = json.loads(mp.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicates)
    except (OSError, ValueError) as exc:
        raise BundleError(f"incomplete bundle: completion manifest {mp.name} unreadable ({exc})") from None
    bad = f"incomplete bundle: {mp.name}"
    if not isinstance(m, dict) or m.get("bundle_schema") != BUNDLE_SCHEMA or m.get("status") != "complete":
        raise BundleError(f"{bad} is not a complete bundle_schema-{BUNDLE_SCHEMA} manifest")
    for k in ("run_id", "init_utc", "window_local_date", "model"):
        if not isinstance(m.get(k), str) or not m[k]:
            raise BundleError(f"{bad} has no {k}")
        if identity is not None and m[k] != identity.get(k):
            raise BundleError(f"{bad} {k} {m.get(k)!r} differs from the metadata")
    if not isinstance(m.get("screening"), bool):
        raise BundleError(f"{bad} has no boolean 'screening' flag")
    files, dirs = m.get("files"), m.get("dirs")
    if not isinstance(files, dict) or not isinstance(dirs, dict):
        raise BundleError(f"{bad} has no files / dirs lists")
    missing = [r for r in REQUIRED_ROLES if r not in files]
    if missing:
        raise BundleError(f"{bad} does not list the required roles {missing}")
    unknown = [r for r in files if r not in KNOWN_ROLES]
    if unknown:
        raise BundleError(f"{bad} lists unknown roles {unknown}")
    listed = [r for r in SCREENING_ROLES if r in files]
    if m["screening"] and len(listed) != len(SCREENING_ROLES):
        raise BundleError(f"{bad} says screening=true but lists only {listed} of {list(SCREENING_ROLES)}")
    if not m["screening"] and listed:
        raise BundleError(f"{bad} says screening=false but lists {listed}")
    base = mp.parent
    seen: dict = {}
    for role, entry in files.items():
        if (not isinstance(entry, dict) or not _safe_rel(entry.get("path")) or isinstance(entry.get("size"), bool)
                or not isinstance(entry.get("size"), int) or entry["size"] < 0 or not _sha_ok(entry.get("sha256"))):
            raise BundleError(f"{bad} entry {role} is malformed (path / size / sha256)")
        if Path(entry["path"]).name != role_file_name(r_tif, role):
            raise BundleError(f"{bad} {role} names another file ({Path(entry['path']).name})")
        p = os.path.normcase(os.path.abspath(base / entry["path"]))
        if p in seen:
            raise BundleError(f"{bad} roles {seen[p]} and {role} name the same file")
        seen[p] = role
    for role in ("rain_raster", "rain_metadata", *POINT_ROLES):
        target = Path(r_tif).with_name(role_file_name(r_tif, role))
        if Path(os.path.abspath(base / files[role]["path"])) != Path(os.path.abspath(target)):
            raise BundleError(f"{bad} {role} is not next to the rain raster")
    if set(dirs) != set(REQUIRED_DIRS):
        raise BundleError(f"{bad} must list exactly the folder entries {list(REQUIRED_DIRS)} (found {sorted(dirs)})")
    a = dirs["archive_run"]
    if not isinstance(a, dict) or not _safe_rel(a.get("path")) or not _sha_ok(a.get("manifest_sha256")):
        raise BundleError(f"{bad} entry archive_run is malformed (path / manifest_sha256)")
    if identity is not None and identity.get("archive_run") and Path(a["path"]).name != identity["archive_run"]:
        raise BundleError(f"{bad} archive_run {Path(a['path']).name!r} is not the download named in the metadata "
                          f"({identity['archive_run']!r})")
    return m


def archive_problem(archive_dir, recorded_sha: str) -> str | None:
    """None when the archived download is intact: manifest.json with the recorded SHA-256 and every raw batch."""
    archive_dir = Path(archive_dir)
    mf = archive_dir / "manifest.json"
    try:
        if not mf.is_file() or sha256_file(mf) != recorded_sha:
            return "archived download missing or its manifest changed"
        n = json.loads(mf.read_text(encoding="utf-8")).get("n_batches")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            return "archived download manifest does not declare its raw batches"
        absent = [k for k in range(n) if not (archive_dir / "raw" / f"batch_{k:03d}.json").is_file()]
        if absent:
            return f"archived download misses {len(absent)} of {n} raw batches"
    except (OSError, ValueError):
        return "archived download unreadable"
    return None


def completion_state(r_tif, q_tif, m: dict) -> dict:
    """{role: problem} for a structurally valid manifest `m`: files missing or changed, archive damaged.

    Empty dict = every listed file and the archived download are exactly as published."""
    base = manifest_path(r_tif).parent
    problems = {}
    expect_q = {"runoff_raster": Path(q_tif), "runoff_metadata": Path(q_tif).with_suffix(".json")}
    for role, entry in m["files"].items():
        p = Path(os.path.abspath(base / entry["path"]))
        if role in expect_q and p != Path(os.path.abspath(expect_q[role])):
            problems[role] = "names another file than the runoff raster of this bundle"
            continue
        try:
            if not p.is_file():
                problems[role] = "missing"
            elif p.stat().st_size != entry["size"] or sha256_file(p) != entry["sha256"]:
                problems[role] = "changed since publication"
        except OSError:
            problems[role] = "unreadable"
    a = m["dirs"]["archive_run"]
    prob = archive_problem(base / a["path"], a["manifest_sha256"])
    if prob:
        problems["archive_run"] = prob
    return problems


def check_completion(r_tif, q_tif, bundle: dict) -> dict:
    """The completion manifest of a bundle_schema-2 bundle (rule 4). Raises BundleError if incomplete."""
    r_meta = bundle["r_meta"]
    m = read_manifest(r_tif, identity={**{k: r_meta.get(k) for k in ("run_id", "init_utc", "window_local_date",
                                                                       "model")},
                                       "archive_run": r_meta.get("archive_run")})
    problems = completion_state(r_tif, q_tif, m)
    if problems:
        role, why = next(iter(problems.items()))
        name = (Path(m["files"][role]["path"]).name if role in m["files"] else role)
        if role == "archive_run":
            raise BundleError(f"incomplete bundle: archived download ({role}) {why}")
        raise BundleError(f"incomplete bundle: {role} ({name}) missing or changed since publication ({why})")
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
