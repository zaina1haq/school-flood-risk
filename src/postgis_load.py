"""Build and check the database copy of the vector data (schema `sfr`, db/schema_sfr.sql, docs/DATABASE.md).

`frames()` reads the local files with the SAME readers the tools use, so that the coordinates in the database are the
coordinates of the tools, bit for bit (EPSG:28191 by pyproj; PostgreSQL's own PROJ is never used for them).
`problems(frames)` checks every key and reference before anything is written. `load(conn, ...)` writes everything in
one transaction: either the whole new copy exists, or the old one is untouched. `check(conn, frames)` compares the
database with the files afterwards.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pandas as pd

from src import config

SCHEMA_SQL = config.ROOT / "db" / "schema_sfr.sql"
NO_POLYGON = {"12410000"}        # "Jerusalem J1": PCBS publishes population estimates for it, but no locality polygon (so it is not in the crosswalk)
SCHEMA_MARK = "school-flood-risk: built by scripts/load_postgis.py"
ORDER = ("data_source", "import_file", "governorate", "locality", "school", "school_locality", "place", "indicator",
         "indicator_level", "indicator_value", "forecast_run")
KEYS = {"data_source": ["source_key"], "import_file": ["file_key"], "governorate": ["pcode"], "locality": ["loc_code"],
        "school": ["school_id"], "school_locality": ["school_id"], "place": ["place_id"], "indicator": ["indicator"],
        "indicator_level": ["indicator", "geography_level"], "indicator_value": ["indicator", "geography_code", "period"],
        "forecast_run": ["run_id"]}
REFERENCES = [("locality", "gov_code", "governorate", "pcbs_code"), ("school_locality", "school_id", "school", "school_id"),
              ("school_locality", "loc_code", "locality", "loc_code"), ("place", "gov_pcode", "governorate", "pcode"),
              ("place", "loc_code", "locality", "loc_code"), ("place", "school_id", "school", "school_id"),
              ("indicator_value", "indicator", "indicator", "indicator"), ("indicator_level", "indicator", "indicator", "indicator")] + [
    (t, "source_key", "data_source", "source_key") for t in ("import_file", "governorate", "locality", "school", "place", "forecast_run")]


def fingerprint(path) -> str:
    """SHA-256 of a data file; a shapefile is identified by its .shp, .dbf and .prj together."""
    p = Path(path)
    parts = [p.with_suffix(x) for x in (".shp", ".dbf", ".prj")] if p.suffix.lower() == ".shp" else [p]
    h = hashlib.sha256()
    for part in parts:
        h.update(part.read_bytes())
    return h.hexdigest()


def _text(v):
    """Text or None (empty and missing source values are NULL, never the word 'nan')."""
    return None if v is None or v is pd.NA or (isinstance(v, float) and v != v) or str(v).strip() == "" else str(v)


def _hex(geom) -> str:
    import shapely
    if geom.geom_type == "Polygon":
        geom = shapely.MultiPolygon([geom])
    return shapely.to_wkb(shapely.set_srid(geom, 28191), hex=True, include_srid=True)


def _csv(path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def frames(pcbs: bool = False) -> dict[str, pd.DataFrame]:
    """The rows of every table. The PCBS indicator tables stay empty unless `pcbs` is set (Basmala's part)."""
    from shapely.geometry import Point

    import geopandas as gpd
    from mcp_server import data
    from mcp_server.responses import SOURCES

    cw = _csv(config.PCBS_CROSSWALK_PATH)
    gov_cw = cw[cw.geography_level == "governorate"].set_index("codab_pcode")
    loc_cw = cw[cw.geography_level == "locality"].set_index("pcbs_code")
    by_moe = {m: c for c, m in loc_cw["moe_locid"].items() if m}

    g = data.governorates()
    gov = pd.DataFrame({"pcode": g.adm2_pcode, "pcbs_code": [gov_cw.pcbs_code.get(p) for p in g.adm2_pcode], "name_en": g.adm2_name,
                        "name_ar": [gov_cw.pcbs_name_ar.get(p) for p in g.adm2_pcode], "region_en": g.adm1_name, "source_key": "codab",
                        "geom": [_hex(x) for x in g.geometry]})

    lo = gpd.read_file(config.PCBS_LOCALITIES_PATH, layer="localities")
    if lo.crs.to_epsg() != 28191:
        raise ValueError("the PCBS localities are expected in EPSG:28191")
    loc = pd.DataFrame({"loc_code": lo.loc_code, "gov_code": lo.gov_code, "moe_locid": [_text(loc_cw.moe_locid.get(c)) for c in lo.loc_code],
                        "name_ar": lo.name_ar, "name_en": lo.name_en, "area_km2": lo.area_km2, "source_key": "pcbs_localities",
                        "geom": [_hex(x) for x in lo.geometry]})

    s = data.schools()
    school = pd.DataFrame({"school_id": s.school_id, "source_id": s.source_id, "name_ar": s.name_ar, "name_en": s.name_en,
                           "authority_inferred": s.authority_inferred, "directorate": s.directorate, "moe_locality_code": s.locality_code,
                           "moe_locality_name": s.locality_name, "grid_row": s["row"], "grid_col": s["col"], "source_key": "moe_schools",
                           "geom": [_hex(x) for x in s.geometry]})
    sl = _csv(config.PCBS_SCHOOL_LOCALITY_PATH)
    school_loc = pd.DataFrame({"school_id": sl.school_id, "loc_code": sl.pcbs_loc_code, "method": sl.method})

    z = _csv(config.GAZETTEER_PATH)
    in_layer = dict(zip(s.source_id.astype(str), s.school_id))

    def locality_of(r):                                             # gazetteer `pcbs_code`: the Ministry code, or the full PCBS code for camps
        if r.linked_to.startswith("pcbs:"):
            return r.linked_to[5:]
        return None if not r.pcbs_code else (r.pcbs_code if r.pcbs_code in loc_cw.index else by_moe.get(r.pcbs_code))
    place = pd.DataFrame({"place_id": z.place_id, "kind": z.kind, "name_ar": z.name_ar, "name_en": z.name_en,
                          "aliases": [x or "[]" for x in z.aliases], "gov_pcode": z.adm2_pcode, "loc_code": [locality_of(r) for r in z.itertuples()],
                          "school_id": [in_layer.get(r.source_id) if r.kind == "school" else None for r in z.itertuples()],
                          "location_method": z.location_method, "source_key": z.source, "source_id": z.source_id,
                          "geom": [_hex(Point(float(r.x), float(r.y))) if r.x and r.y else None for r in z.itertuples()]})

    pi = _csv(config.PCBS_INDICATORS_PATH)
    ind = pd.DataFrame({"indicator": pi.indicator, "label_ar": pi.indicator_label_ar, "label_en": pi.indicator_label_en, "unit": pi.unit}).drop_duplicates()
    val = pd.DataFrame({k: pi[k] for k in ("indicator", "geography_level", "geography_code", "period")}
                       | {"value": [float(v) if v else None for v in pi.value]}
                       | {k: pi[k] for k in ("data_type", "source_title", "source_url", "accessed", "note")})
    known = set(cw.pcbs_code) | {"PS", "WB", "GS"} | NO_POLYGON
    if unknown := sorted(set(val.geography_code) - known):
        raise ValueError(f"PCBS geography codes that are not in the crosswalk: {unknown[:10]}")
    lvl = val[["indicator", "geography_level"]].drop_duplicates().reset_index(drop=True)   # published levels (Basmala, 17 Dec)
    if not pcbs:
        ind, lvl, val = ind.iloc[:0], lvl.iloc[:0], val.iloc[:0]

    tables = {"governorate": gov, "locality": loc, "school": school, "school_locality": school_loc, "place": place,
              "indicator": ind.reset_index(drop=True), "indicator_level": lvl, "indicator_value": val, "forecast_run": forecast_runs()}
    used = sorted(set().union(*(t.source_key for t in tables.values() if "source_key" in t)))
    tables["data_source"] = pd.DataFrame([{"source_key": k, "name": SOURCES[k]["name"], "licence": SOURCES[k].get("licence"),
                                           "source_date": SOURCES[k].get("date"), "url": SOURCES[k].get("url")} for k in used])
    files = [("governorates", "codab", config.BOUNDARIES_ADM2_PATH, gov), ("localities", "pcbs_localities", config.PCBS_LOCALITIES_PATH, loc),
             ("schools", "moe_schools", config.SCHOOLS_PRIMARY_PATH, school), ("school_locality", None, config.PCBS_SCHOOL_LOCALITY_PATH, school_loc),
             ("crosswalk", None, config.PCBS_CROSSWALK_PATH, cw), ("gazetteer", None, config.GAZETTEER_PATH, place)]
    if pcbs:
        files.append(("pcbs_indicators", None, config.PCBS_INDICATORS_PATH, val))
    tables["import_file"] = pd.DataFrame([{"file_key": k, "source_key": src, "file_name": Path(p).relative_to(config.ROOT).as_posix(),
                                           "sha256": fingerprint(p), "n_rows": len(t)} for k, src, p, t in files])
    return {k: _clean(tables[k]) for k in ORDER}


def forecast_runs() -> pd.DataFrame:
    """Metadata of every complete and consistent forecast run on this computer."""
    from mcp_server import data
    cols = ["run_id", "forecast_day", "model_run_utc", "window_start_utc", "window_end_utc", "published_utc", "bundle_schema", "rain_file", "runoff_file", "source_key"]
    rel = lambda p: Path(p).resolve().relative_to(config.ROOT.resolve()).as_posix()
    return pd.DataFrame([[r.run_id, r.window_local_date, r.init_utc, r.rain_meta["window_start_utc"], r.rain_meta["window_end_utc"], r.published_utc,
                          str(r.schema), rel(r.rain_path), rel(r.runoff_path), "forecast"] for r in data.discover_runs()], columns=cols)


def _clean(t: pd.DataFrame) -> pd.DataFrame:
    """Text columns: empty -> None. Numbers stay numbers."""
    t = t.reset_index(drop=True).astype(object)
    for c in t.columns:
        t[c] = pd.Series([_text(v) if isinstance(v, str) or v is None or v is pd.NA or v != v else (v.item() if hasattr(v, "item") else v) for v in t[c]], dtype=object)
    return t


def problems(tables: dict) -> list[str]:
    """Everything that would break a key or a reference (empty list = the import can start)."""
    out = []
    for name, key in KEYS.items():
        t = tables[name]
        if t[key].isna().any().any():
            out.append(f"{name}: empty key")
        if n := int(t.duplicated(key).sum()):
            out.append(f"{name}: {n} duplicated keys, e.g. {t[t.duplicated(key)].iloc[0][key].tolist()}")
    for child, col, parent, pkey in REFERENCES:
        missing = sorted(set(tables[child][col].dropna()) - set(tables[parent][pkey].dropna()))
        if missing:
            out.append(f"{child}.{col}: {len(missing)} values not in {parent}.{pkey}, e.g. {missing[:3]}")
    if bad := sorted(set(tables["school"].school_id) ^ set(tables["school_locality"].school_id)):
        out.append(f"schools without a verified locality, or the reverse: {bad[:5]}")
    return out


# ------------------------------------------------------------------------------------------------ database
def _copy(cur, name: str, t: pd.DataFrame, schema: str = "sfr") -> None:
    from psycopg import sql
    q = sql.SQL("COPY {}.{} ({}) FROM STDIN").format(sql.Identifier(schema), sql.Identifier(name), sql.SQL(", ").join(map(sql.Identifier, t.columns)))
    with cur.copy(q) as out:
        for row in t.itertuples(index=False, name=None):
            out.write_row(row)


def load(conn, tables: dict, rebuild: bool = False) -> None:
    """Create the schema and fill it, in one transaction. An existing schema is replaced only with `rebuild`, and only if it is ours."""
    if found := problems(tables):
        raise ValueError("the files are not consistent, nothing was written:\n- " + "\n- ".join(found))
    with conn.transaction(), conn.cursor() as cur:
        old = cur.execute("SELECT obj_description(oid, 'pg_namespace') FROM pg_namespace WHERE nspname = 'sfr'").fetchone()
        if old and old[0] != SCHEMA_MARK:
            raise RuntimeError("a schema `sfr` exists that this project did not make; nothing was changed")
        if old and not rebuild:
            raise RuntimeError("the schema `sfr` already exists; use --rebuild to replace it with a fresh copy of the files")
        if old:
            cur.execute("DROP SCHEMA sfr CASCADE")
        cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        for name in ORDER:
            _copy(cur, name, tables[name])
        if bad := [r for r in check(conn, tables) if not r["ok"]]:
            raise RuntimeError("the copy differs from the files, so it was cancelled: " + json.dumps(bad, ensure_ascii=False)[:1500])
    with conn.cursor() as cur:                                      # fresh statistics, so that the planner can choose the indexes
        for name in ORDER:
            cur.execute(f"ANALYZE sfr.{name}")                      # noqa: S608 (fixed names from ORDER)


def load_forecast_runs(conn) -> int:
    """Replace only the list of forecast runs (after a forecast refresh)."""
    t = _clean(forecast_runs())
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM sfr.forecast_run")
        _copy(cur, "forecast_run", t)
    return len(t)


SYNC_OPTIONS = "-c statement_timeout=10000 -c lock_timeout=5000"


def sync_forecast_runs(connect=None) -> dict:
    """Bring sfr.forecast_run in line with the published bundles. Never raises; reads the files, writes only this table.

    Called by scripts/refresh_forecast.py after the refresh has finished and released its lock. The table is information
    only (the tools choose a forecast from the bundles), so a database that is off changes nothing about the forecast;
    the next hourly call catches up. `status`: updated | unchanged | not_available | failed."""
    try:
        import psycopg
    except ImportError:
        return {"status": "not_available", "reason": "driver_not_installed"}
    env = os.environ.get
    try:
        conn = (connect or psycopg.connect)(host=env("PGHOST", "localhost"), port=env("PGPORT", "5432"), dbname=env("PGDATABASE", "school_flood_risk"),
                                            user="sfr_loader", connect_timeout=3, autocommit=True, application_name="sfr_forecast_sync", options=SYNC_OPTIONS)
    except psycopg.Error:                                          # the driver's text may name the user and host
        return {"status": "not_available", "reason": "no_connection"}
    try:
        with conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("LOCK TABLE sfr.forecast_run IN SHARE ROW EXCLUSIVE MODE")       # first the lock, then the files: the last writer has the newest list
            t = _clean(forecast_runs())
            before = cur.execute("SELECT count(*) FROM sfr.forecast_run").fetchone()[0]
            if not len(t) and before:
                return {"status": "failed", "reason": "no_published_run_found", "runs": before}        # folder missing or unreadable: keep the list
            cur.execute("DROP TABLE IF EXISTS pg_temp.new_run")
            cur.execute("CREATE TEMP TABLE new_run (LIKE sfr.forecast_run) ON COMMIT DROP")
            _copy(cur, "new_run", t, schema="pg_temp")
            different = cur.execute("SELECT count(*) FROM ((TABLE new_run EXCEPT TABLE sfr.forecast_run) UNION ALL "
                                    "(TABLE sfr.forecast_run EXCEPT TABLE new_run)) d").fetchone()[0]
            if different:
                cur.execute("DELETE FROM sfr.forecast_run")
                cur.execute("INSERT INTO sfr.forecast_run SELECT * FROM new_run")
            return {"status": "updated" if different else "unchanged", "runs": len(t), "runs_before": before}
    except psycopg.errors.UndefinedTable:
        return {"status": "not_available", "reason": "schema_missing"}
    except Exception as exc:  # noqa: BLE001 (the transaction is rolled back: the old list stays)
        return {"status": "failed", "reason": type(exc).__name__}


def check(conn, tables: dict) -> list[dict]:
    """Compare the database with the files: one row per check."""
    out = []

    def add(name, got, want):
        out.append({"check": name, "ok": got == want, "database": got, "expected": want})

    def one(q, *args):
        return conn.execute(q, args).fetchone()[0]

    for name in ORDER:
        add(f"rows of {name}", one(f"SELECT count(*) FROM sfr.{name}"), len(tables[name]))        # noqa: S608
    for name in ("governorate", "locality", "school", "place"):
        key = KEYS[name][0]
        rows = dict(conn.execute(f"SELECT {key}, encode(ST_AsEWKB(geom), 'hex') FROM sfr.{name} WHERE geom IS NOT NULL").fetchall())   # noqa: S608
        want = {k: g.lower() for k, g in zip(tables[name][key], tables[name].geom) if g}
        add(f"geometries of {name} are identical to the files (every coordinate, EPSG:28191)", sum(rows.get(k) == v for k, v in want.items()) if len(rows) == len(want) else -1, len(want))
    for name in ("governorate", "locality", "school", "school_locality"):
        t = tables[name]
        cols = [c for c in t.columns if c != "geom"]
        rows = {r[0]: r for r in conn.execute(f"SELECT {', '.join(cols)} FROM sfr.{name}").fetchall()}      # noqa: S608
        add(f"attributes of {name} are identical to the files", sum(rows.get(r[0]) == r for r in t[cols].itertuples(index=False, name=None)), len(t))
    t = tables["school"]
    add("invalid geometries", one("SELECT (SELECT count(*) FROM sfr.governorate WHERE NOT ST_IsValid(geom)) + (SELECT count(*) FROM sfr.locality WHERE NOT ST_IsValid(geom))"), 0)
    add("geometries in another coordinate system", one("SELECT count(*) FROM (SELECT geom FROM sfr.governorate UNION ALL SELECT geom FROM sfr.locality UNION ALL SELECT geom FROM sfr.school "
                                                       "UNION ALL SELECT geom FROM sfr.place) g WHERE geom IS NOT NULL AND ST_SRID(geom) <> 28191"), 0)
    add("spatial indexes", one("SELECT count(*) FROM pg_indexes WHERE schemaname = 'sfr' AND indexdef ILIKE %s", "%USING gist%"), 4)
    add("schools inside the polygon of Nablus governorate", one("SELECT count(*) FROM sfr.school s JOIN sfr.governorate g ON ST_Covers(g.geom, s.geom) WHERE g.pcode = %s", config.NABLUS_ADM2_PCODE), len(t))
    add("schools inside the polygon of their verified locality", one("SELECT count(*) FROM sfr.school s JOIN sfr.school_locality USING (school_id) JOIN sfr.locality l USING (loc_code) WHERE ST_Covers(l.geom, s.geom)"), len(t))
    add("PCBS values that are not available (NULL, not 0)", one("SELECT count(*) FROM sfr.indicator_value WHERE value IS NULL"), int(tables["indicator_value"].value.isna().sum()))
    v = tables["indicator_value"]                         # every PCBS value exactly as in the file (Basmala, 17 Dec)
    stored = {(a, b, c): x for a, b, c, x in conn.execute("SELECT indicator, geography_code, period, value FROM sfr.indicator_value").fetchall()}
    add("PCBS values identical to the file (exact)", sum(stored.get((a, b, c), "missing") == x for a, b, c, x in
                                                         zip(v.indicator, v.geography_code, v.period, v.value)), len(v))
    return out
