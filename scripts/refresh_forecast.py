"""Step 8.2: refresh tomorrow's forecast (R, Q, school screening) and publish it for the MCP server.

Usage (from the project folder, with the virtual environment):
    .venv\\Scripts\\python scripts\\refresh_forecast.py            # refresh now
    .venv\\Scripts\\python scripts\\refresh_forecast.py --no-screening
    .venv\\Scripts\\pythonw scripts\\refresh_forecast.py --quiet     # scheduled task (AUD2-F02): one line

Exit code: 0 = published / up to date / kept existing; 2 = no forecast for tomorrow available;
3 = another refresh is running; 1 = failed. The report is printed as JSON and appended to
data/processed/forecast_refresh_log.jsonl. Needs internet (Open-Meteo); nothing is published when the
checks fail, and an archived forecast is never presented as tomorrow's.

Afterwards, when the refresh has released its lock, the list of runs in PostgreSQL (sfr.forecast_run) is brought
in line with the published bundles. This step is optional: it never changes the status or the exit code, and its
last result is in data/processed/forecast_database_sync.json. --no-database leaves it out.

To run it automatically, see scripts/scheduling/install_refresh_task.ps1 and docs/FORECAST_REFRESH.md
(hourly task, missed-run recovery, no overlap). Scheduling is a manual step on each machine. An error
that escapes the refresh itself (e.g. a broken environment) is still written to the refresh log.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: F401  (sets the PROJ environment first)
from src.postgis_load import sync_forecast_runs  # noqa: E402
from src.refresh import REPORT_LOG, refresh  # noqa: E402

SYNC_STATUS = REPORT_LOG.with_name("forecast_database_sync.json")

EXIT = {"published": 0, "up_to_date": 0, "kept_existing": 0, "no_forecast_available": 2, "busy": 3, "failed": 1}


def update_database_list() -> dict:
    """Never raises: the forecast is already published and does not depend on the database."""
    try:
        out = sync_forecast_runs()
    except Exception as exc:  # noqa: BLE001
        out = {"status": "failed", "reason": exc.__class__.__name__}
    try:
        tmp = SYNC_STATUS.with_suffix(".tmp")
        tmp.write_text(json.dumps({"checked_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), **out}), encoding="utf-8")
        tmp.replace(SYNC_STATUS)
    except OSError:
        pass
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-screening", action="store_true", help="do not build the school screening table")
    ap.add_argument("--no-database", action="store_true", help="do not renew the list of runs in PostgreSQL")
    ap.add_argument("--quiet", action="store_true", help="print one summary line instead of the full report")
    args = ap.parse_args(argv)
    try:
        report = refresh(screening=not args.no_screening)
        if report["status"] != "busy" and not args.no_database:      # the running refresh does it itself
            report["database_list"] = update_database_list()
    except Exception as exc:                       # never silent under a scheduler: log it, exit 1
        report = {"status": "failed", "reason": f"refresh crashed: {exc.__class__.__name__}: {exc}",
                  "checked_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")}
        try:
            REPORT_LOG.parent.mkdir(parents=True, exist_ok=True)
            with open(REPORT_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(report) + "\n")
        except OSError:
            pass
    if args.quiet:
        print(f"{report['status']}: {report.get('reason', '')}")
    else:
        print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    return EXIT.get(report["status"], 1)


if __name__ == "__main__":
    sys.exit(main())
