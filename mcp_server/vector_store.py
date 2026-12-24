"""Where the school tools select schools: the local files or PostGIS (docs/DATABASE.md).

Two questions are answered here, and nothing else: which schools lie within a distance of a point, and which lie in an
area. The rules are the same for both stores and are the approved ones:

- circle: straight-line distance in EPSG:28191 from the centre to the school's MoE point <= radius (a point exactly on
  the circle belongs to it; CIRCLE_TOL_M only absorbs the last bit of floating-point rounding);
- governorate or drawn polygon: the point lies inside or ON the boundary (`covers`, not `contains`).

Settings (environment):
  SFR_VECTOR_BACKEND   "files" (default) or "postgis"
  SFR_VECTOR_FALLBACK  "files" (default): if PostGIS cannot be used, the files answer AND the answer says so;
                       "none": the tool returns data_unavailable instead
  PGHOST, PGPORT, PGDATABASE, PGUSER   default localhost, 5432, school_flood_risk, sfr_reader
The password is never a setting of the project: libpq reads it from the user's own pgpass.conf.

Safety: fixed SQL with bound parameters; a read-only session with time limits; a role that could write is refused; and
the checksum of the school file stored at the import must equal the file on this computer, so that an old copy is never used.
"""
from __future__ import annotations

import logging
import os
import threading
import time

import numpy as np

from src import config
from mcp_server import data

log = logging.getLogger("mcp_server.vector_store")
BACKENDS = ("files", "postgis")
CIRCLE_TOL_M = 1e-9
RETRY_S = 30.0                        # after a failure the database is asked again only after this time
FALLBACK_WARNING = "postgis_unavailable_files_used"
POINT = "ST_SetSRID(ST_MakePoint(%(x)s, %(y)s), 28191)"
SQL_NEAR = (f"SELECT s.school_id, ST_Distance(s.geom, {POINT}) AS d FROM sfr.school s "
            f"WHERE ST_DWithin(s.geom, {POINT}, %(r)s) ORDER BY d, s.school_id")
SQL_GOVERNORATE = ("SELECT s.school_id FROM sfr.school s JOIN sfr.governorate g ON ST_Covers(g.geom, s.geom) "
                   "WHERE g.pcode = %(pcode)s")
SQL_POLYGON = "SELECT s.school_id FROM sfr.school s WHERE ST_Covers(ST_GeomFromWKB(%(wkb)s, 28191), s.geom)"
SQL_READY = ("SELECT (SELECT sha256 FROM sfr.import_file WHERE file_key = 'schools'), (SELECT sha256 FROM sfr.import_file WHERE file_key = 'governorates'), "
             "has_table_privilege('sfr.school', 'INSERT, UPDATE, DELETE, TRUNCATE'), (SELECT count(*) FROM sfr.school)")


class StoreUnavailable(Exception):
    """PostGIS cannot be used now; `reason` is a fixed code without private details."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _PostGIS:
    def __init__(self):
        self.lock, self.conn, self.failed_until, self.reason = threading.Lock(), None, 0.0, ""

    def _connect(self):
        try:
            import psycopg
        except ImportError:
            raise StoreUnavailable("driver_not_installed") from None
        from src.postgis_load import fingerprint
        env = os.environ.get
        try:
            conn = psycopg.connect(host=env("PGHOST", "localhost"), port=env("PGPORT", "5432"), dbname=env("PGDATABASE", "school_flood_risk"),
                                   user=env("PGUSER", "sfr_reader"), connect_timeout=2, autocommit=True, application_name="sfr_mcp_server",
                                   options="-c default_transaction_read_only=on -c statement_timeout=5000")
        except psycopg.OperationalError as exc:
            log.warning("PostGIS connection failed: %s", type(exc).__name__)          # the driver's text may name the user and host
            raise StoreUnavailable("no_connection") from None
        try:
            schools, governorates, can_write, n = conn.execute(SQL_READY).fetchone()
            if can_write:
                raise StoreUnavailable("role_is_not_read_only")
            if n != len(data.schools()) or schools != fingerprint(config.SCHOOLS_PRIMARY_PATH) or governorates != fingerprint(config.BOUNDARIES_ADM2_PATH):
                raise StoreUnavailable("database_copy_is_out_of_date")
        except StoreUnavailable:
            conn.close()
            raise
        except psycopg.Error as exc:
            conn.close()
            log.warning("PostGIS is not ready: %s", type(exc).__name__)
            raise StoreUnavailable("schema_missing") from None
        return conn

    def query(self, sql: str, params: dict) -> list[tuple]:
        with self.lock:
            if time.monotonic() < self.failed_until:
                raise StoreUnavailable(self.reason)
            for attempt in (1, 2):
                fresh = self.conn is None
                try:
                    if fresh:
                        self.conn = self._connect()
                    return self.conn.execute(sql, params).fetchall()
                except StoreUnavailable as exc:
                    self._fail(exc.reason)
                    raise
                except Exception as exc:  # noqa: BLE001 (driver errors: the server stopped, the query was cancelled)
                    log.warning("PostGIS query failed: %s", type(exc).__name__)
                    self.close()
                    if fresh or attempt == 2:                       # an old connection may have been cut: try once with a new one
                        self._fail("query_failed")
                        raise StoreUnavailable("query_failed") from None
        raise StoreUnavailable("query_failed")

    def _fail(self, reason):
        self.reason, self.failed_until = reason, time.monotonic() + RETRY_S

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
        self.conn = None


POSTGIS = _PostGIS()


def _settings() -> tuple[str, str]:
    backend = os.environ.get("SFR_VECTOR_BACKEND", "files").strip().lower() or "files"
    fallback = os.environ.get("SFR_VECTOR_FALLBACK", "files").strip().lower() or "files"
    if backend not in BACKENDS or fallback not in ("files", "none"):
        raise data.DataUnavailable("SFR_VECTOR_BACKEND must be files or postgis, and SFR_VECTOR_FALLBACK files or none")
    return backend, fallback


def _select(sql: str, params: dict, predicate: str, from_files) -> tuple[list, dict]:
    """(rows, what was used). `from_files()` gives the same rows from the files."""
    backend, fallback = _settings()
    info = {"requested": backend, "used": backend, "predicate": predicate if backend == "postgis" else None, "fallback_reason": None}
    if backend == "postgis":
        try:
            return POSTGIS.query(sql, params), info
        except StoreUnavailable as exc:
            if fallback == "none":
                raise data.DataUnavailable(f"the PostGIS database cannot be used ({exc.reason}) and SFR_VECTOR_FALLBACK is none") from None
            info.update(used="files", predicate=None, fallback_reason=exc.reason)
    return from_files(), info


def _index(rows) -> np.ndarray:
    where = {sid: i for i, sid in enumerate(data.schools()["school_id"])}
    return np.array([where[r[0]] for r in rows], dtype=int)


def warnings(info: dict | None) -> list[str]:
    return [FALLBACK_WARNING] if info and info["fallback_reason"] else []


def schools_within(x: float, y: float, radius_m: float) -> tuple[np.ndarray, np.ndarray, dict]:
    """(indexes in data.schools(), distances in metres, what was used), nearest first; equal distances by school_id."""
    limit = float(radius_m) + CIRCLE_TOL_M

    def files():
        s = data.schools()
        d = np.hypot(s.geometry.x.to_numpy() - x, s.geometry.y.to_numpy() - y)
        ids = s["school_id"].to_numpy()
        return sorted(((ids[i], float(d[i])) for i in np.nonzero(d <= limit)[0]), key=lambda r: (r[1], r[0]))

    rows, info = _select(SQL_NEAR, {"x": float(x), "y": float(y), "r": limit}, "ST_DWithin, ST_Distance", files)
    return _index(rows), np.array([r[1] for r in rows], dtype=float), info


def schools_covered(geom, governorate_pcode: str | None = None) -> tuple[np.ndarray, dict]:
    """(indexes in data.schools() in file order, what was used) of the schools in or on a polygon (EPSG:28191)."""
    import shapely

    def files():
        s = data.schools()
        hit = shapely.covers(geom, shapely.points(s.geometry.x.to_numpy(), s.geometry.y.to_numpy()))
        return [(sid,) for sid in s["school_id"].to_numpy()[hit]]

    if governorate_pcode:
        rows, info = _select(SQL_GOVERNORATE, {"pcode": governorate_pcode}, "ST_Covers (join with the stored governorate boundary)", files)
    else:
        rows, info = _select(SQL_POLYGON, {"wkb": shapely.to_wkb(geom)}, "ST_Covers (the given polygon)", files)
    return np.sort(_index(rows)), info
