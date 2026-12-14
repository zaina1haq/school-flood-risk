# Step 8.2 — Automatic forecast refresh (16 Dec 2026)

**Code:** `src/refresh.py` (`refresh()`), command `scripts/refresh_forecast.py`. **Tests:** `tests/test_refresh.py` (16, fake Open-Meteo, no internet).
**Branch:** `integration-2026-12-15`. Authorised by Zaina (overnight authorisation, §5).
**No new science.** The refresh only connects existing, tested steps:
- `src.rain` (ECMWF IFS through the Open-Meteo Single Runs API, one pinned run, the T11 local-day window, the preceding-hour rule, nearest model grid point on the master grid);
- `src.runoff.runoff_raster` (SCS-CN, Ia = 0.2 S, NoData stays NoData);
- `src.forecast_bundle.validate_bundle` (the same check as the MCP server);
- `src.schools.screening_for_run`.

No threshold, weight or probability was added. FHI and runoff stay separate.

## 1. What a refresh does

1. **Target day:** tomorrow in Asia/Hebron at the time of the call. The window is local 00:00 → 00:00, so it is 23, 24 or 25 h long on daylight-saving days.
2. **Which run:** asks Open-Meteo for the current ECMWF IFS run (`meta.json`; a run is used 10 minutes after it appears, as Open-Meteo advises).
3. **Cache:** if tomorrow's bundle from that same model run is already published, it downloads nothing and returns `up_to_date`. If the pointer does not name that bundle, the pointer is corrected.
4. **Produce in a staging folder** (`data/external/_refresh_staging/<time>`):
   - download the pinned run and archive the raw answers plus a manifest;
   - rebuild R from the archive;
   - compute Q;
   - write the metadata (the same fields as notebook 05, plus `run_id`, `timezone`, `produced_by`);
   - build the school screening table (CSV + GeoPackage, 31 columns).
5. **Checks before anything is published.** Any failure means nothing is published; the staging folder is kept for inspection.
   - Every model point has every hour of the window (protects against partial downloads).
   - The downloaded run is the chosen run.
   - R covers exactly the valid S cells; Q is NaN exactly where R or S is NaN; 0 ≤ Q ≤ R; Q = 0 where R ≤ 0.2 S; Q > 0 where R > 0.2 S.
   - The shared bundle check passes and the bundle's day is tomorrow.
6. **Publication:**
   - Every destination is checked first: an existing file is **never overwritten**. A name clash stops the refresh before anything is moved.
   - Files are then moved (`os.replace`, atomic per file) in this order: archive folder → R point files → Q raster + metadata → R raster → R metadata (the file that makes the run discoverable) → screening table → pointer `data/processed/forecast_latest.json` (temporary file + `os.replace`).
   - Archived runs stay where they are.
7. **Lock:** one refresh at a time (`data/external/openmeteo/.refresh.lock`). A lock older than 2 h is treated as abandoned and replaced; the report says so.
8. **Report:** returned as JSON, printed by the command and appended to `data/processed/forecast_refresh_log.jsonl`. Paths are project-relative.

| `status` | Meaning | Exit code |
| --- | --- | --- |
| `published` | new forecast for tomorrow published | 0 |
| `up_to_date` | tomorrow's forecast from the current model run already published | 0 |
| `kept_existing` | Open-Meteo not reachable; tomorrow's already-published forecast is kept | 0 |
| `no_forecast_available` | no forecast for tomorrow can be produced (offline with nothing published, or the newest run does not cover tomorrow within +90 h); **nothing is substituted** | 2 |
| `busy` | another refresh is running | 3 |
| `failed` | a download, check or publication step failed (reason given); nothing published | 1 |

**Never an archive as tomorrow's forecast:**
- When no forecast for tomorrow can be produced, the pointer is **not** moved.
- The MCP server answers "tomorrow" only with a run whose day is tomorrow at call time (`mcp_server.data.select_forecast`, freshness rule). Otherwise it answers `no_forecast` and describes the latest run without using it.
- Tested in `test_old_pointer_is_never_moved_to_present_an_archive_as_tomorrow`.

## 2. How to run it

```
.venv\Scripts\python scripts\refresh_forecast.py               # needs internet (Open-Meteo, free, no key)
.venv\Scripts\python scripts\refresh_forecast.py --no-screening
```

To make it automatic, schedule the command, e.g. with Windows Task Scheduler every 6 hours, about 15 minutes after the 00 / 06 / 12 / 18 UTC runs appear. **Scheduling was not set up on any machine** (it changes the computer's configuration; a manual step for Zaina). Running it often is harmless: the cache makes repeated calls `up_to_date`.

## 3. Real refresh (16 Dec, 01:25 local time = 14 Dec 23:25 UTC)

- `published`: target day **2026-12-16**; ECMWF IFS run **2026-12-14 12:00 UTC** (the newest on the server); window 15 Dec 22:00 → 16 Dec 22:00 UTC (24 h).
- 121 model points (98 used); largest assignment distance 5.62 km; R 0–3.2 mm (mean 0.375); 563,470 valid cells.
- All five physical checks passed. Screening: 323 schools, all `no_modelled_runoff` (R stays below Ia = 0.2 S everywhere).
- Published:
  - `data/external/openmeteo/ecmwf_ifs_2026121412_req20261214T2325Z/`
  - `data/processed/rain/wb_R_ecmwf_ifs_2026121412_for20261216*`
  - `data/processed/runoff/wb_Q_ecmwf_ifs_2026121412_for20261216.*`
  - `results/` + `data/processed/school_screening_nablus_ecmwf_ifs_2026121412_for20261216.*`
  - `data/processed/forecast_latest.json`
- A second call 4 minutes later: `up_to_date`, nothing downloaded.
- `point_query` without a date now answers with "current forecast for tomorrow (2026-12-16)". After 16 Dec begins, the same run becomes "forecast for today", and later "ARCHIVED". It is never served as tomorrow's again.
- These data outputs are not committed (they are a live run, not a reference).

## 4. Changes to shared code (for Basmala)

- `src.schools.write_screening(table, geometry, run=None, csv_dir=None, gpkg_dir=None)`: two optional folders, so the refresh can write into staging. Existing calls are unchanged.
- `src.rain.model_run_info(session=None, sleep=time.sleep)`: optional `sleep`, used by the tests. Behaviour unchanged.
- Forecast Q metadata from the refresh now also records `run_id` and `timezone`. `validate_bundle` already compares them when both files have them.

## 5. Limitations

- Needs internet at refresh time. Without it, the last published forecast for tomorrow is kept, or none is given.
- One deterministic run (no ensemble, no probability). 9 km model grid copied to 100 m cells; daily total, no intensity (the existing limitations `rain_9km`, `no_intensity`, `single_run`).
- Not tested: a real 23 h or 25 h day against the live API (unit-tested with the fake API: 24 Oct 2026 = 25 h); a crash in the middle of publication (each move is atomic, but a crash between moves can leave a complete Q without its R metadata. Such a run is not discoverable and not pointed to; the report of the next run does not clean it up).
- Old staging folders of failed runs are kept for inspection and are not deleted automatically.
