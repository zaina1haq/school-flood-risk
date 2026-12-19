# Step 8.2 — Automatic forecast refresh (implemented 15 Dec 2026; updated 15 Dec by the pre-agent stabilization)

**Code:** `src/refresh.py` (`refresh()`), command `scripts/refresh_forecast.py`, scheduling `scripts/scheduling/install_refresh_task.ps1`. **Tests:** `tests/test_refresh.py` (16) and `tests/test_pre_agent_stabilization.py` (84; failure injection, recovery, provenance, pointer, freshness), fake Open-Meteo, no internet.
**Updated 15 Dec (pre-agent stabilization, `docs/PRE_AGENT_STABILIZATION.md`):** transactional publication with a completion manifest and recovery (AUD2-F04), mandatory provenance `bundle_schema 2` (AUD2-F05), one pointer contract (AUD2-F06), refresh status file (AUD2-F03), scheduling proposal (AUD2-F02).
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
3. **Recovery, then cache:**
   - Files of an earlier publication that never reached its commit point (bundle_schema 2, no completion manifest, e.g. the laptop was switched off mid-publication) are **moved** to `data/external/_refresh_staging/_quarantine/` (never deleted). They were never visible to readers. Legacy bundles and complete bundles are never moved.
   - **Damaged published bundles (AUD3-F03, 15 Dec follow-up).** Every bundle_schema-2 bundle *with* a completion manifest is classified by `src.refresh.classify_bundle`. Readers stay strict: a bundle is visible only when `validate_published` passes.

     | State | Meaning | Action |
     | --- | --- | --- |
     | `complete` | everything as published | untouched |
     | `screening_damaged` | core R/Q, point files and archived download as published; school screening missing or changed | screening rebuilt in staging from the published R/Q and checked (both files present, one row per school); damaged files quarantined; new files moved in; manifest rewritten **last** with the new checksums (`repaired_utc`, original `published_utc` kept) |
     | `core_damaged` | a core or point file missing or changed, or R/Q failing the bundle check | rebuilt in staging **only** from an intact archived download of the **same run**. "Intact" means its `manifest.json` SHA-256 is as recorded and every raw batch is present. The rebuild must name the same run_id, model run, day and model, pass every publication check, and reproduce every surviving published file (same values, grid and metadata; only the write stamps `created_utc` / `git_commit` may differ). Then damaged files are quarantined, rebuilt ones moved in and the manifest rewritten last. Otherwise the whole bundle is quarantined, manifest first, and the report says it cannot be rebuilt. Nothing is fabricated and the run identity never changes |
     | `manifest_invalid` | unreadable, malformed or incomplete manifest | quarantined (manifest first) |
     | `rule_violation` | files exactly as published but refused by the current rules | left in place and reported |

     Quarantine is `data/external/_refresh_staging/_quarantine/`, so nothing is deleted. The archived download stays in place. A failed repair caused by something transient (e.g. the school layer is unreadable) leaves the bundle in place and is retried by the next refresh. A definitive failure frees the destination, so repeated refreshes can never stay blocked by a name clash. If the damaged run is still the current model run, the next refresh downloads it again. That is a **new download**, with a new, reported `run_id`, because the request time is part of the id. If not, the last valid forecast for that day, if any, keeps being served. Every case is reported in `damaged_bundles` and in the warnings. Tested in `tests/test_audit_followup.py`: missing screening CSV / GeoPackage, corrupted R, missing Q, altered provenance, missing points, malformed manifests, damaged archive, a rebuild that differs, a failed repair, crashes during recovery, and repeated attempts.
   - If a **complete** bundle for tomorrow from that same model run is already published (R, Q, metadata, completion manifest, and both school screening files), it downloads nothing and returns `up_to_date`. If only the screening files are missing, they are rebuilt from the published bundle (`screening_outputs_restored`); if that fails, the status is `failed`, never `up_to_date`. If the pointer does not name the bundle, or is invalid in any way, it is rewritten.
4. **Produce in a staging folder** (`data/external/_refresh_staging/<time>`):
   - download the pinned run and archive the raw answers plus a manifest;
   - rebuild R from the archive;
   - compute Q;
   - write the metadata (the same fields as notebook 05, plus `run_id`, `timezone`, `produced_by`, `bundle_schema: 2` and, for R, `archive_run`);
   - build the school screening table (CSV + GeoPackage, 31 columns).
5. **Checks before anything is published.** Any failure means nothing is published; the staging folder is kept for inspection.
   - Every model point has every hour of the window (protects against partial downloads).
   - The downloaded run is the chosen run.
   - R covers exactly the valid S cells; Q is NaN exactly where R or S is NaN; 0 ≤ Q ≤ R; Q = 0 where R ≤ 0.2 S; Q > 0 where R > 0.2 S.
   - The shared bundle check passes and the bundle's day is tomorrow.
6. **Publication = a transaction with one commit point (AUD2-F04):**
   - Every destination (and the completion manifest) is checked first: an existing file is **never overwritten**. A name clash stops the refresh before anything is moved.
   - Files are moved (`os.replace`, atomic per file): R point files (their metadata carries `bundle_schema 2`) → Q raster + metadata → R raster → R metadata → screening CSV + GeoPackage → archived download folder.
   - **Commit point:** the completion manifest `data/processed/rain/wb_R_<run>.bundle.json` is written last (temporary file + `os.replace`). It lists every file with its size and SHA-256, and the archived download with the SHA-256 of its `manifest.json`.
   - Then the pointer `data/processed/forecast_latest.json` (temporary file + `os.replace`). If only the pointer fails, the bundle is published and complete; the report warns `pointer_not_updated` and the next refresh corrects the pointer.
   - Readers (`mcp_server.data`, and `up_to_date`) accept a bundle_schema-2 run only through `validate_published`: the manifest must exist and every listed file must still match. So files moved before the commit point are invisible, whatever the reader scans.
   - If a move fails, the moves already made are undone (rollback to staging). If the process dies, step 3 of the next refresh quarantines what was left. Tested at every step (`tests/test_pre_agent_stabilization.py`).
   - Archived runs stay where they are.
7. **Lock:** one refresh at a time (`data/external/openmeteo/.refresh.lock`). A lock older than 2 h is treated as abandoned and replaced; the report says so.
8. **Report:** returned as JSON, printed by the command and appended to `data/processed/forecast_refresh_log.jsonl`. Paths are project-relative.
9. **Status (AUD2-F03):** `data/processed/forecast_refresh_status.json` (written atomically while the lock is held): last attempt (time, status, reason, target day), last success (`published` / `up_to_date`: time, run id, model run), last successful provider check (time, newest run on Open-Meteo) and last provider error. The MCP server reads it to say whether a newer model run exists; it never contacts the provider itself.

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

### 1.1 List of runs in PostgreSQL (18 December 2026)

After `refresh()` has ended and released its lock, the command brings `sfr.forecast_run` in line with the valid bundles (`sync_forecast_runs()` in `src/postgis_load.py`). The table is information only; the tools never choose a forecast from it.

- **It cannot disturb the forecast.** The step only reads the bundles. It changes neither status, exit code, pointer, manifest nor recovery. It has a short connection limit (3 s), a lock limit (5 s) and a limit per SQL statement (10 s).
- **All or nothing.** One transaction compares the whole list and replaces it only if something differs. If no bundle can be read, the old list stays.
- **It catches up.** If the database is off, the next hourly run does it. It is skipped when another refresh is running (`busy`) and with `--no-database`.
- **Result:** `database_list` in the printed report, and `data/processed/forecast_database_sync.json`: `updated`, `unchanged`, `not_available` or `failed`, with a reason without private details.

Tests: `tests/test_forecast_list_sync.py`. First real run, 18 December 14:49 local: 6 runs became 9, and `load_postgis.py --check` passes completely.

**Example of a refused download (18 December, 12:20 UTC).** Open-Meteo returned two different series for the same model point, at the first check after the 06 UTC run appeared. The refresh published nothing and kept the valid forecast. The next attempt, at 12:47 UTC, succeeded. A mixture of two model runs at the provider is the likely cause, but it was not proven.

## 2. How to run it

```
.venv\Scripts\python scripts\refresh_forecast.py               # needs internet (Open-Meteo, free, no key)
.venv\Scripts\python scripts\refresh_forecast.py --no-screening
```

### 2.1 Scheduling (AUD2-F02): installed on Zaina's computer since 17 December 2026

`scripts/scheduling/install_refresh_task.ps1` defines one Windows Task Scheduler task per user. Without arguments it **only prints** the task XML and writes it to `scripts/scheduling/refresh_task.generated.xml` (git-ignored). It registers the task only with `-Install`.

| Setting | Value | Why |
| --- | --- | --- |
| Program | `<project>\.venv\Scripts\pythonw.exe scripts\refresh_forecast.py --quiet` | the project's own interpreter; no console window |
| Working directory | the project folder (found from the script's own location; no user name in the file) | relative data paths |
| Triggers | every hour at minute 20; and 5 min after log-on | the refresh itself chooses the run (`choose_run`: newest ECMWF IFS run, 10 min after it appears); a call with nothing new costs one metadata request (`up_to_date`); a new run is published at most about 1 h after Open-Meteo has it |
| Missed runs | `StartWhenAvailable = true` | after sleep or shutdown, one missed run starts as soon as the laptop is back |
| Overlap | `MultipleInstancesPolicy = IgnoreNew`, plus the refresh lock | never two refreshes at once |
| Time limit | 30 min | a hung download is stopped |
| Asleep / off | `WakeToRun = false`: nothing runs; at wake / log-on the missed run starts | the laptop is never woken |
| Offline | runs anyway (`RunOnlyIfNetworkAvailable = false`) | the attempt is recorded (`kept_existing` / `no_forecast_available`) and retried next hour |
| Account | current user, `InteractiveToken`, `LeastPrivilege` | no stored password, no admin rights; runs only while the user is logged on |
| Logs | `forecast_refresh_log.jsonl`, `forecast_refresh_status.json`, Task Scheduler "Last Run Result" (exit code) | an exception that escapes `refresh()` is also logged by the command |

Install (owner's decision; changes the computer's configuration):

```
powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1            # review the XML
powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1 -Install   # register
schtasks /Run /TN "\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh"                             # run once
schtasks /Query /TN "\SchoolFloodRisk\SchoolFloodRisk-ForecastRefresh" /V /FO LIST              # last result
powershell -ExecutionPolicy Bypass -File scripts\scheduling\install_refresh_task.ps1 -Uninstall
```

The scheduled refresh writes data; the MCP tools (and the future agent) stay read-only and never start it.

## 3. Real refreshes (work date 15 Dec local time; forecast target day 16 Dec)

First real refresh: 15 Dec 01:25 local time (Asia/Hebron, UTC+2) = 14 Dec 23:25 UTC.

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

Second real refresh (pre-agent stabilization): 15 Dec 13:45 local time = 11:45 UTC, with the new transactional publication.
- `published`: target day **2026-12-16**; ECMWF IFS run **2026-12-15 00:00 UTC** (the newest on Open-Meteo at that moment); run id `ecmwf_ifs_2026121500_req20261215T1145Z`; `bundle_schema 2` with completion manifest.
- 121 model points (98 used); R 0–12.4 mm (mean 1.653); 563,470 valid cells; all physical checks passed; screening 323 schools, all `no_modelled_runoff`.
- Tomorrow's forecast is now this run (the 14 Dec 12 UTC run for the same day stays, valid and labelled; it is no longer the newest).
- MCP `school_profile` / `point_query` report: `model_run_utc` 2026-12-15T00:00Z, `published_utc` from the completion manifest, `provider.status = latest_run_at_last_check`, `refresh_status = published`.

## 4. Changes to shared code (for Basmala)

- `src.schools.write_screening(table, geometry, run=None, csv_dir=None, gpkg_dir=None)`: two optional folders, so the refresh can write into staging. Existing calls are unchanged.
- `src.rain.model_run_info(session=None, sleep=time.sleep)`: optional `sleep`, used by the tests. Behaviour unchanged.
- Forecast Q metadata from the refresh now also records `run_id` and `timezone`. `validate_bundle` already compares them when both files have them.
- 15 Dec (stabilization): `src.rain.build_rain(..., extra_tags=None)` (optional provenance tags; values unchanged; statistics only of valid cells, AUD2-F12); new bundles carry `bundle_schema: 2`; `src.forecast_bundle.validate_published`, `load_pointer`, `write_completion`; `write_screening` unchanged.

## 5. Limitations

- Needs internet at refresh time. Without it, the last published forecast for tomorrow is kept, or none is given.
- One deterministic run (no ensemble, no probability). 9 km model grid copied to 100 m cells; daily total, no intensity (the existing limitations `rain_9km`, `no_intensity`, `single_run`).
- Not tested: a real 23 h or 25 h day against the live API (unit-tested with the fake API: 24 Oct 2026 = 25 h).
- Crash during publication: tested with injected failures at every step (rollback, invisibility, quarantine and republication). Not tested: a power cut inside one `os.replace` (the operating system's guarantee is relied on) or a disk that stops between writing a temporary file and renaming it.
- A refresh process killed outside Python (power loss) leaves its lock file; the next refresh treats a lock older than 2 h as abandoned, so up to 2 h of scheduled runs report `busy`.
- Old staging folders of failed runs and the quarantine are kept for inspection and are not deleted automatically.
- Damaged **legacy** bundles are never repaired or moved (they have no manifest to check against); readers refuse them.
- A core repair writes new metadata write stamps (`created_utc`, `git_commit`) for the rebuilt files; values, grid and provenance are those of the original publication.
- Interrupted recovery: a crash during a repair leaves the bundle invisible, and the next refresh repeats the repair. If a crash happens while a definitively damaged bundle is being quarantined, the remaining files are quarantined by the next refresh like any interrupted publication, together with the archived download they name (moved, not deleted).
- Legacy bundles (model runs before 2026-12-15 00:00 UTC) have no completion manifest; they are checked with the legacy provenance rules (`docs/PRE_AGENT_STABILIZATION.md`, AUD2-F05).
