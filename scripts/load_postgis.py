"""Copy the project's vector data into the local database school_flood_risk (schema `sfr`).

    .venv\\Scripts\\python scripts\\load_postgis.py                  first import
    .venv\\Scripts\\python scripts\\load_postgis.py --rebuild         replace the copy after a data file changed
    .venv\\Scripts\\python scripts\\load_postgis.py --check           only compare the database with the files
    .venv\\Scripts\\python scripts\\load_postgis.py --forecast-runs   only renew the list of forecast runs
    .venv\\Scripts\\python scripts\\load_postgis.py --dry-run         only check the files; no database is used

Needs scripts/create_database.py to have been run once. It logs in as sfr_loader; PostgreSQL's client library takes the
password from your own password file, this script never sees or prints it.
`--pcbs` also copies the PCBS indicator values (to be used once Basmala has agreed to the two tables).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401  (environment fix before rasterio / pyproj)
from src import postgis_load as P  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("rebuild", "check", "forecast-runs", "dry-run", "pcbs"):
        ap.add_argument(f"--{name}", action="store_true")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.dry_run:
        t = P.frames(pcbs=a.pcbs)
        print("\n".join(f"{k:16} {len(v):6} rows" for k, v in t.items()))
        found = P.problems(t)
        print("problems:", *(found or ["none"]), sep="\n- ")
        return 1 if found else 0

    import os

    import psycopg
    try:
        conn = psycopg.connect(host=os.environ.get("PGHOST", "localhost"), port=os.environ.get("PGPORT", "5432"),
                               dbname=os.environ.get("PGDATABASE", "school_flood_risk"), user="sfr_loader", connect_timeout=5, autocommit=True)
    except psycopg.OperationalError as exc:
        print("No connection as sfr_loader:", str(exc).strip().splitlines()[-1], "\nRun scripts/create_database.py first.")
        return 1
    with conn:
        if a.forecast_runs:
            print("forecast runs:", P.load_forecast_runs(conn))
            return 0
        has_pcbs = a.pcbs
        if a.check:
            has_pcbs = conn.execute("SELECT EXISTS (SELECT 1 FROM sfr.indicator_value)").fetchone()[0]
        t = P.frames(pcbs=has_pcbs)
        if not a.check:
            try:
                P.load(conn, t, rebuild=a.rebuild)
            except (ValueError, RuntimeError) as exc:
                print("STOPPED:", exc)
                return 1
        rows = P.check(conn, t)
        for r in rows:
            print(f"{'ok  ' if r['ok'] else 'FAIL'} {r['check']}: {r['database']}" + ("" if r["ok"] else f" (expected {r['expected']})"))
        return 0 if all(r["ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
