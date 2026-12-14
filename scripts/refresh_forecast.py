"""Step 8.2: refresh tomorrow's forecast (R, Q, school screening) and publish it for the MCP server.

Usage (from the project folder, with the virtual environment):
    .venv\\Scripts\\python scripts\\refresh_forecast.py            # refresh now
    .venv\\Scripts\\python scripts\\refresh_forecast.py --no-screening

Exit code: 0 = published / up to date / kept existing; 2 = no forecast for tomorrow available;
3 = another refresh is running; 1 = failed. The report is printed as JSON and appended to
data/processed/forecast_refresh_log.jsonl. Needs internet (Open-Meteo); nothing is published when the
checks fail, and an archived forecast is never presented as tomorrow's.

To run it automatically, schedule this command (e.g. Windows Task Scheduler, every 6 hours, a few
minutes after the ECMWF IFS runs appear on Open-Meteo). Scheduling is a manual step on each machine.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: F401  (sets the PROJ environment first)
from src.refresh import refresh  # noqa: E402

EXIT = {"published": 0, "up_to_date": 0, "kept_existing": 0, "no_forecast_available": 2, "busy": 3, "failed": 1}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-screening", action="store_true", help="do not build the school screening table")
    args = ap.parse_args(argv)
    report = refresh(screening=not args.no_screening)
    print(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    return EXIT.get(report["status"], 1)


if __name__ == "__main__":
    sys.exit(main())
