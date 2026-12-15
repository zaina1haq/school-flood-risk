# Pre-agent backend stabilization — independent audit corrections (15 Dec 2026)

- **Branch:** `integration-2026-12-15`, starting from HEAD `c24c405` (13 MCP tools, 512 tests).
- **Work date:** 15 Dec 2026, local time (Asia/Hebron, UTC+2). The forecast target day in this document is 16 Dec 2026. Times marked UTC are UTC.
- **Not committed:** Git writes were not authorised for this session. The manual staging and commit commands are in §6.
- **Unchanged:**
  - branches `zaina`, `main`, `basmala`, `backup/zaina-partA-2026-12-15`;
  - Basmala's UI commit `a524aaf` (read only);
  - no operating-system scheduled task was created.
- **No science changed:**
  - master grid and CRS;
  - FHI breaks and classification;
  - SCS-CN with Ia = 0.2 S;
  - school buffers (I1, I2);
  - forecast source (ECMWF IFS via Open-Meteo, one pinned run).

Findings are numbered **AUD2-F01 … F13**, separate from the Stage 4 findings F01–F10.

## 1. Summary

| ID | Finding | Priority | Owner | Status |
| --- | --- | --- | --- | --- |
| AUD2-F01 | Model cache not found by the MCP stdio subprocess | P0 | Zaina | ✅ fixed and verified |
| AUD2-F02 | Recurring refresh not set up | P1 | Zaina | ✅ reproducible task definition; ☐ **installation awaits approval** |
| AUD2-F03 | "Tomorrow's forecast" ≠ newest model run; freshness facts missing | P1 | Zaina | ✅ fixed and verified |
| AUD2-F04 | Partial publication visible to readers | P1 | Zaina | ✅ fixed; failure injection at every step |
| AUD2-F05 | Provenance not mandatory in both metadata files | P1 | Zaina | ✅ fixed (`bundle_schema 2` + explicit legacy policy) |
| AUD2-F06 | `AttributeError` on a pointer that is valid JSON of the wrong type | P2 | Zaina | ✅ fixed (one pointer contract) |
| AUD2-F07 | NBL-1071 locality disagreement | — | **Basmala** | documented, not redesigned (§4) |
| AUD2-F08 | RAG index freshness | — | **Basmala** | documented (§4) |
| AUD2-F09 | Retrieval quality | — | **Basmala** | documented; thresholds unchanged (§4) |
| AUD2-F10 | UI forecast selection and cache | — | **Basmala** | documented + contract proposal (§4, §5) |
| AUD2-F11 | Project setup guide / reproducibility | — | Zaina (+ Basmala for RAG/UI parts) | ✅ `docs/SETUP_GUIDE.md` (follow-up stage, §8) |
| AUD2-F12 | NaN RuntimeWarnings in `build_rain` | P3 | Zaina | ✅ fixed |
| AUD2-F13 | Repository hygiene | — | Zaina | ✅ policy + ignore rules; nothing deleted |

**Verification (15 Dec, §3):**
- Full suite: **600 passed, 0 failed, 0 skipped, 0 warnings** in Zaina's provisioned environment. This is not unconditional; see the prerequisites and Codex's differing results in §3.
- Real stdio server: 13 tools.
- MCP Inspector CLI.
- Offline document search with no cache variable.
- One real refresh through the new publication path.
- QGIS and screening references reproduced.

## 2. Findings

### AUD2-F01 — Persistent FastEmbed cache (P0)

**Root cause:**
- `src/rag.py` created `TextEmbedding(MODEL)` without `cache_dir`.
- fastembed then uses `FASTEMBED_CACHE_PATH`, or else the system temp folder.
- The MCP stdio client starts the server with a reduced environment (`mcp.client.stdio.get_default_environment()`), so that variable was not inherited.
- In the subprocess, the server looked in the temp folder, found no model, and could not search.
- This reproduces the audit: 511 / 512 with the variable only in the parent, and 503 / 512 with no cache.

**Change:**
- `src/model_cache.py` (new) resolves the folder explicitly, in this order:
  1. `$SFR_MODEL_CACHE` (project variable, which an MCP client can forward in its `env` block);
  2. `$FASTEMBED_CACHE_PATH`;
  3. the platform user cache folder `platformdirs.user_cache_dir("fastembed_cache", appauthor=False, opinion=False)`.

  The platform default is resolved through the operating system, not from a user name or an environment variable: on Windows it is `%LOCALAPPDATA%\fastembed_cache`, the folder already provisioned on Zaina's machine, so nothing was copied.
- `src/rag.py`: `load_embedder(allow_download)` passes `cache_dir`. Search uses `local_files_only=True`, so it never downloads during a request and works offline. A missing model raises `ModelUnavailable`.
- `mcp_server/tools/library_tools.py`: `ModelUnavailable` becomes `data_unavailable`. The message names the variable and the provisioning command, never a local path.
- `scripts/provision_rag_model.py` (new) downloads the model once (`--check`: offline load only). Index building keeps downloading on first use, as before.
- No third-party code changed, no model copied into temporary folders, no test skipped.

**Tests (`tests/test_mcp_part_b.py`, +4):**
- resolution order;
- stdio subprocess with **no** cache variable and `HF_HUB_OFFLINE=1` → search answers with citations;
- folder forwarded explicitly through the client `env` → search answers;
- **empty** temporary cache folder + offline → structured `data_unavailable` naming `$SFR_MODEL_CACHE` and `provision_rag_model.py`, no local path in the message, other tools unaffected, nothing downloaded.

**Remaining:** on a new machine the model must be provisioned once with internet (≈ 240 MB).

### AUD2-F02 — Operational forecast scheduling (P1)

**Inspected:**
- no project task exists in Task Scheduler (read-only query);
- documentation said "every 6 hours, manual".

**Proposal (not installed):** `scripts/scheduling/install_refresh_task.ps1`. Without arguments it prints the task XML and writes it to `scripts/scheduling/refresh_task.generated.xml` (git-ignored); `-Install` registers it; `-Uninstall` removes it. Task settings:
- **program:** `.venv\Scripts\pythonw.exe scripts\refresh_forecast.py --quiet`, run in the project folder;
- **triggers:** hourly at :20, and 5 minutes after log-on;
- `StartWhenAvailable` (missed-run recovery after sleep or shutdown);
- `WakeToRun = false`;
- `MultipleInstances = IgnoreNew` (no overlap; the refresh also holds its own lock);
- 30-minute time limit;
- runs on battery;
- runs offline too, so each attempt is recorded;
- current user, `InteractiveToken`, `LeastPrivilege`.

The full table and install commands are in `docs/FORECAST_REFRESH.md` §2.1.

**Why hourly:**
- The refresh already chooses the newest run that has been available for 10 minutes (`choose_run`), so the interval only sets the maximum delay (about 1 hour).
- A call with nothing new costs one small metadata request (`up_to_date`).
- No new availability assumption was introduced.

**Logs:**
- `forecast_refresh_log.jsonl` (every attempt);
- `forecast_refresh_status.json` (last attempt, last success, last provider check);
- the Task Scheduler "Last Run Result" (exit code).

`refresh_forecast.py` now also logs an exception that escapes `refresh()`, and `--quiet` prints one line.

**Separation:** the scheduled refresh is the only writer. The MCP tools and the future agent stay read-only and never start it.

**Tests:**
- CLI quiet mode and crash logging;
- the script registers nothing without `-Install`.

The XML was generated in print-only mode and parsed; after that, 0 tasks existed under `\SchoolFloodRisk\`.

**Needs your approval:** `install_refresh_task.ps1 -Install` (changes the computer's configuration).

### AUD2-F03 — Forecast freshness (P1)

**Root cause:** a forecast was labelled only by its target day (`freshness_status`). Several questions were not distinguished:
- whether a run targets tomorrow;
- whether it is the newest validated local run;
- whether it is the newest run the provider has;
- when it was published, and how old the model run is.

**Change:**
- `src/refresh.py` writes `data/processed/forecast_refresh_status.json` atomically under the lock. It records:
  - the last attempt (time, status, reason);
  - the last success (`published` / `up_to_date`: time, run id, model run);
  - the last successful provider check (time, newest run on Open-Meteo);
  - the last provider error.
- `mcp_server/data.py`: `forecast_freshness_info` is added to every forecast answer.
  - In `technical.forecast_freshness`:
    - `forecast_day`, `targets_tomorrow`, `freshness_status`;
    - `model_run_utc`, `published_utc` (+ source: completion manifest / pointer / file creation), `model_age_hours`;
    - `provenance_schema`;
    - `latest_local_validated`, `is_newest_local_run`, `newer_local_run_for_same_day`;
    - `provider` {`status`: `latest_run_at_last_check` | `newer_run_on_provider` | `unverified`, `latest_run_utc`, `checked_utc`, `note`};
    - `last_refresh_attempt`, `last_successful_refresh`, `refresh_status`, `refresh_reason`.
  - In `simple`: `model_run_utc`, `model_age_hours`, `provider_check`.
  - Warnings `forecast_newer_model_run_exists` and `forecast_newer_local_run_exists`.
  - Limitation `provider_run_unverified` when the provider check is missing or never succeeded; the note then says so explicitly.
- `describe_layer` (forecast layers): `refresh_status`, and per run `published_utc` and `provenance_schema`.
- **No threshold:**
  - ages and times are reported, never judged;
  - the server never contacts the provider;
  - archived runs stay available on explicit request and are labelled `past` / `archived_forecast`, never "tomorrow".

**Tests:**
- facts after a publication;
- the provider announcing a newer run → warning, and the run is still tomorrow's;
- no status file → `unverified` + limitation;
- an archived run is never tomorrow (age 51.0 h);
- `describe_layer` with and without status.

### AUD2-F04 — Atomic publication and recovery (P1)

**Root cause:**
- `src/refresh.py` moved files one by one (archive → point files → Q → R tif → R json → screening → pointer).
- Readers discover runs by scanning `wb_R_*.json`, so a run became visible when its R metadata arrived, before its screening files and pointer.
- A crash between moves left partial files, and the next refresh did not clean them up.
- `up_to_date` did not require the screening outputs.

**Definition: a complete forecast bundle (`bundle_schema 2`)** contains:
- R raster + metadata;
- point-id raster + metadata;
- points CSV;
- Q raster + metadata;
- the school screening CSV + GeoPackage;
- the archived download folder;
- the **completion manifest** `data/processed/rain/wb_R_<run>.bundle.json`, which lists every file with size and SHA-256, plus the SHA-256 of the archive's `manifest.json`.

**Transaction:**
1. Check every destination, and the manifest, for a clash before the first move.
2. Move the files (`os.replace`, never overwriting). The point-id metadata goes first, so any leftover is identifiable as schema 2. The archive folder goes last.
3. **Commit point:** write the completion manifest (temporary file + `os.replace`).
4. Write the pointer (temporary file + `os.replace`).

**Consequences:**
- **Readers:** `src/forecast_bundle.validate_published` accepts a schema-2 run only with its manifest, and only if every listed file still matches. Discovery, the pointer and `up_to_date` all use it, so files before the commit point are invisible, whatever a reader scans.
- **Failure during the moves:** rollback to staging; the previous forecast and pointer are unchanged.
- **Process death:** the next refresh **quarantines** (moves, never deletes) leftover schema-2 files that have no manifest, into `data/external/_refresh_staging/_quarantine/`, then republishes.
- **Protected files:** bundles with a manifest, even damaged ones (readers refuse those), and legacy bundles are never moved.
- **Pointer failure after the commit:** the bundle is published and complete; warning `pointer_not_updated`, and the next refresh corrects it.
- **`up_to_date`** requires a complete bundle **and** both screening files. If they are missing, they are rebuilt from the published bundle (`screening_outputs_restored`); if that fails, the status is `failed`.
- **Concurrent readers:**
  - published files are never rewritten;
  - rasters are cached by file identity;
  - the manifest is replaced atomically.
- **Concurrent refreshes:** the refresh lock (`O_EXCL`), plus `IgnoreNew` in the task.

**Failure-injection tests (`tests/test_pre_agent_stabilization.py`)**, for each of the 11 phases (point-id metadata, point-id raster, points CSV, Q raster, Q metadata, R raster, R metadata, screening CSV, screening GeoPackage, archive folder, commit):
- *ordinary error* → rollback; the files of every data folder are byte-identical; pointer unchanged; the previous run is still tomorrow's forecast; status recorded;
- *simulated process death* (a `BaseException` that skips rollback) → the unfinished run is invisible to discovery, the pointer and selection; the next refresh quarantines it, republishes it completely, and the previous run is untouched.

Plus:
- death after the commit point;
- pointer write failure;
- `up_to_date` requiring screening;
- a published file changed afterwards (refused, never moved);
- legacy files never touched.

All use temporary folders and the fake Open-Meteo.

**Limits of the claim:**
- Each step is atomic (`os.replace` on one volume), and the bundle becomes visible at one atomic step.
- A power cut inside a single `os.replace`, or a disk that fails mid-rename, relies on the operating system and was not tested.
- A lock left by a killed process blocks for up to 2 hours (`busy`).

### AUD2-F05 — Mandatory forecast provenance (P1)

**Root cause:** `validate_bundle` compared provenance fields only when **both** files had them, so removing `run_id` and `init_utc` from a copy of the Q metadata was accepted (the audit's case).

**Change (`src/forecast_bundle.check_provenance`, explicit compatibility policy):**
- **`bundle_schema 2`** (all new bundles from the refresh):
  - R **and** Q both declare it, and both carry `run_id`, `model`, `init_utc`, `window_local_date`, `window_start_utc`, `window_end_utc`, `window_hours` and `timezone`;
  - Q carries `R_source` (= the R file name) and R carries `archive_run` (rain-source linkage);
  - every field is well formed: UTC times ending in `Z`, an ISO day, whole hours 23–25, a real time zone;
  - the fields are equal in R and Q;
  - model and time zone are the project's (`ecmwf_ifs`, `Asia/Hebron`).
- **Legacy** (no `bundle_schema`):
  - accepted **only for model runs before 2026-12-15 00:00 UTC**, so a new bundle cannot escape by omitting the field;
  - R must carry all 8 fields;
  - Q must carry `R_source`, `model`, `init_utc`, `window_local_date`, `window_start_utc`, `window_end_utc` and `window_hours` (the 12 and 13 Dec Q files were written without `run_id` and `timezone`, which cannot be added afterwards without rewriting archived files);
  - fields present in both must be equal.
- **Both versions:**
  - window coherence: end − start = `window_hours`;
  - the window starts at local midnight of `window_local_date`;
  - the model run is not after the window start.
- Scenario bundles (`TEST_wb_*`) are unchanged.

**Real files:**
- the four project forecast bundles of 11–14 Dec pass as legacy (the pre-T11 `_from…_24h` run stays excluded as before);
- the bundle refreshed today is schema 2.

**Tests:**
- every field removed from schema-2 Q (9 cases) and from R (4 cases);
- the audit case on a legacy bundle;
- omitting `bundle_schema` on a new run;
- 9 malformed values;
- 3 incoherent windows;
- 5 contradictions (schema in one file only, unknown schema, `run_id` / day mismatch, foreign model);
- scenarios unchanged.

Two synthetic fixtures in `tests/test_schools.py` now carry full provenance; their assertions are unchanged.

### AUD2-F06 — Invalid forecast pointer (P2)

**Root cause:** `src.refresh._ensure_pointer` called `.get` on the parsed JSON, so a pointer `[]` raised `AttributeError`. The MCP reader had its own, separate checks.

**Change:** `src/forecast_bundle.load_pointer` is the single reader for the refresh and the server. It returns `(body, paths, problem)` and never raises for bad content. Problems it reports:
- missing file → no problem;
- invalid JSON / empty file;
- not an object (list, null, number);
- missing fields;
- non-text fields;
- an invalid day;
- empty paths or NUL characters;
- names that are not `wb_R_*.tif` / `wb_Q_*.tif`;
- files that do not exist.

Relative paths are read from the pointer folder; absolute paths stay accepted for compatibility (existing tests and pointers). The reader then requires `validate_published`, so a pointer to an **incomplete** bundle is refused. The refresh replaces an invalid pointer and warns `invalid pointer replaced: …`.

**Tests:**
- 11 bad pointer contents: reported, never raised; the reader falls back to validated discovery; the refresh repairs the pointer;
- a missing pointer;
- a pointer to an incomplete bundle.

### AUD2-F12 — NaN warnings (P3)

**Root cause:** `build_rain` called `nanmin` / `nanmean` / `nanmax` on an all-NaN array after a partial download, which raised 3 RuntimeWarnings.

**Change:**
- statistics only of finite cells (`None` when there are none);
- new field `valid_rain_cells`;
- the partial download is still refused.

No global warning filter was added.

**Tests:** a partial download with RuntimeWarning turned into an error is still `failed` ("miss hours"); `build_rain` statistics are `None` without warnings.

### AUD2-F13 — Repository hygiene

**Working tree before this work:** `tests/acceptance/qgis_reference.qgz` was modified (timestamp only), plus these untracked items:
- the two odd-named roadmap files;
- the two course PDFs;
- `docs/course/`;
- `docs/figures/qgis_validation/03_R_voronoi.pgw`;
- `fhi_breaks_provisional.json`;
- `school-flood-risk-data_H6-H7-H8.zip`;
- the live 16 Dec screening CSV.

All were preserved; nothing was deleted.

**Policy (proposed; ignore rules added to `.gitignore`):**
1. **Generated live forecast outputs are never committed** (rasters, metadata, manifests, pointer, status, logs, staging, quarantine). They are under `data/` (already ignored). New rule: `results/school_screening_nablus_ecmwf_ifs_*.csv`.
2. **Acceptance fixtures are explicit:** the tracked 12 Dec screening table stays tracked (a negation rule names it). New fixtures are added by name, never by pattern.
3. **Never committed:**
   - raw data, course PDFs, RAG PDFs and index, embedding caches;
   - handoff archives (`*.zip` from Drive), credentials;
   - generated scheduler XML (`scripts/scheduling/*.generated.xml`).
4. **Stage files by name only** (no `git add .` / `-A`).
5. **Decisions for Zaina:**
   - commit or discard the timestamp-only change of `qgis_reference.qgz` (suggestion: `git restore` it, after checking that it is only the timestamp);
   - move the two odd-named roadmap files and the course PDFs out of the project root (they are not project inputs);
   - keep the handoff ZIP outside OneDrive once Basmala's data is confirmed.

### Documentation and dates

The overnight work happened on **15 Dec 2026, local time**:
- commits `d6399e0`–`c24c405` at 00:54–01:42, UTC+2;
- the first real refresh at 01:25 local = 14 Dec 23:25 UTC.

Earlier documents and code comments called this "16 Dec", which is the forecast target day.

**Corrected:**
- every work-date label in `docs/`, `src/`, `mcp_server/`, `scripts/` and `tests/`;
- `PROGRESS_REVIEW` 8.2, which now says "published the forecast for **16 Dec**";
- `FORECAST_REFRESH` §3 separates work date and target day.

`STAGE5_VALIDATION_2026-12-16.md` keeps its file name, because other documents link to it, and has a date note. UTC timestamps were left unchanged. Outdated statuses were updated:
- `MCP_TOOLS` line 3 ("Part B not started");
- `PROGRESS_REVIEW` 8.2;
- `REQUIREMENTS_TRACEABILITY` R-T, G6 and M2i;
- `FORECAST_REFRESH` limitations (a crash is now handled and tested).

## 3. Verification (15 Dec 2026)

| Check | Result |
| --- | --- |
| Focused tests: `test_pre_agent_stabilization.py` | 84 passed |
| Focused tests: AUD2-F01 tests in `test_mcp_part_b.py` | 4 passed (subprocess, empty cache, forwarding, order) |
| Full suite without `FASTEMBED_CACHE_PATH` / `SFR_MODEL_CACHE` | **600 passed, 0 failed, 0 skipped, 0 warnings** (73 s) |
| Full suite with `FASTEMBED_CACHE_PATH` set (Zaina's user setting) | **600 passed, 0 failed, 0 skipped, 0 warnings** (73 s) |
| Real stdio server (client with reduced environment, `HF_HUB_OFFLINE=1`) | 13 tools, all read-only; `school_profile` forecast with freshness block; `search_documents` cites Shadeed 2023 p. 16; `describe_layer` shows refresh status and runs (3 legacy + 1 schema 2) |
| MCP Inspector CLI (v2) | `tools/list` = 13; `point_query` (lat/lon) ok with `forecast_freshness` (schema 2, `latest_run_at_last_check`); `point_query` "Nablus" → `ambiguous_place` (clarification state); `search_documents` ok (5 passages) |
| Graphical Inspector | not opened |
| Real refresh (11:45 UTC) | `published`, run 2026-12-15 00 UTC for 16 Dec, `bundle_schema 2` + completion manifest; R 0–12.4 mm; 323 schools, all `no_modelled_runoff`; status file written |
| Scientific references | Q = `scs_runoff(R, S)` exactly (max \|ΔQ\| = 0, identical NaN masks) for all 4 bundles; QGIS Q80 difference 0, Ia 3.1e-6; screening tables of 12 Dec, 16 Dec (14 Dec 12 UTC run) and 16 Dec (15 Dec 00 UTC run) reproduced with 0 differences (typed comparison, 323 × 31) |
| Scheduling | XML generated in print-only mode and parsed; **not installed** |

**What 600/600 means, and what it does not.** The result above is for one environment. It is not a guarantee for every deployment.

- **Prerequisites of that run:**
  - Windows 11, project `.venv` with the pinned `requirements.txt`.
  - The FastEmbed model was provisioned (`scripts/provision_rag_model.py`) **at the folder the test process resolves**: here the platform default `%LOCALAPPDATA%\fastembed_cache`.
  - The private data handoff and processed datasets were present under `data/`, along with the published live forecast bundles and the RAG index.
- **Different results observed by Codex** in the independent audit, explained by the follow-up verification:
  - **11 failures:** the model was not provisioned at any folder the process resolves. 8 in-process RAG tests plus 3 stdio-subprocess tests.
  - **597 passed + 3 failed:** the parent process had a cache, but the subprocess's platform default pointed elsewhere. The 3 subprocess tests assumed the platform default holds the model.
  - Reproduced here: with `SFR_MODEL_CACHE` set to an empty folder and `HF_HUB_OFFLINE=1`, the result is 8 failed / 592 passed.
- These differences are an environment prerequisite plus a test-design defect in the 3 subprocess tests. They are corrected in the independent-audit follow-up stage (Checkpoint 2), not hidden.

## 4. Coordination with Basmala (not redesigned here)

- **AUD2-F07 — NBL-1071:**
  - Its PCBS polygon locality differs from its MoE locality code.
  - `aggregate` by `locality` uses the polygon; `school_profile` shows both.
  - Basmala decides which is right; nothing is moved between geographies meanwhile.
- **AUD2-F08 — RAG index freshness:**
  - The shipped index has 188 chunks; a rebuild gives 191, because the project documents changed (`STAGE5_VALIDATION_2026-12-16.md` §1.4).
  - Proposal:
    - record the SHA-256 of every corpus file in `index_meta.json`;
    - have `search_documents` report `index_built_utc` and whether the corpus changed since;
    - rebuild after the final documents.
  - Owner: Basmala (`scripts/build_rag_index.py`).
- **AUD2-F09 — Retrieval quality:**
  - Unchanged: `NO_MATCH_SCORE = 0.62`, `MIN_COSINE = 0.25`, BM25 weight 0.35.
  - Benchmark 10 / 10; off-topic 4 / 4 refused (`STAGE5_VALIDATION` §1.4).
  - Any re-tuning is Basmala's, with the benchmark.
- **AUD2-F10 — UI forecast selection and cache (`a524aaf`, read only):**
  - Problems in `app/mock_agent.py::_screening()`:
    - it picks "the latest" screening CSV by globbing `results/` and taking the newest `window_local_date`;
    - it caches the result with an `lru_cache` that is never cleared.
  - Consequences:
    1. a past day can be shown as current;
    2. a newer refresh is not seen until restart;
    3. two runs for the same day are separated only by file name;
    4. a screening file can be read while a refresh is still publishing (CSV moved, manifest not yet written).
  - **Required change:**
    - the UI never selects forecast files itself; it shows what the agent returns from the MCP tools (`technical.forecast`, §5);
    - for an overview table it calls `schools_in_area` / `aggregate`;
    - any UI cache is keyed by `run_id` + `published_utc`.
- **Interface changes since `a524aaf`** that the UI must read:
  - Stage 4 renames: `pct_of_valid_area_with_runoff`; `group.all_results_summary` / `displayed_results_summary`; `n_candidates` / `n_displayed`; `*_display`;
  - Part B fields (`docs/MCP_PART_B.md` §4);
  - error code `incompatible_geography`;
  - the freshness fields above;
  - warnings `forecast_newer_model_run_exists` and `forecast_newer_local_run_exists`;
  - limitation `provider_run_unverified`.

## 5. Proposed final H9 interface contract (for agreement with Basmala)

Based on Basmala's `app/contract.py` (`a524aaf`), kept as the base, plus the MCP results. Proposal only: nothing in her branch was changed.

1. **Call (unchanged):** `answer(messages, selection=None, context=None) -> dict`. Selections: point / polygon (EPSG:4326) / school. `context` is passed back unchanged.
2. **Response keys (unchanged):** `status`, `text`, `options`, `layers`, `table`, `sources`, `limitations`, `technical`, `trace`, `context`. Plan-9.1 aliases (`answer_text` / `map_layers` / `tool_trace`) stay accepted.
3. **Status mapping from MCP error codes:**

| MCP result | `status` | What the agent does |
| --- | --- | --- |
| `ok` | `ok` | answer; carry `limitations` and the disclaimer |
| `ambiguous_place` | `clarify` | `options` = candidate labels; selected one goes into `context.place_id` |
| `needs_radius` | `clarify` | `options` such as "500 م" / "1 كم" |
| `invalid_input` | `clarify` (user-fixable) or `error` | ask one focused question |
| `unknown_place`, `no_results`, `outside_coverage`, `no_data` | `ok` | say so plainly; never "no flood" / "safe" |
| `no_forecast` | `ok` | depends on `error.details` (corrected 15 Dec, AUD3-F04; see the table below). Never described as "no flood" |
| `incompatible_geography` | `ok` | show the published levels; never divide or move values |
| `too_large` | `clarify` | ask for a smaller area |
| `data_unavailable`, `internal_error` | `error` | technical message only; not "no flood" |

   **`no_forecast` and related cases, mapped by the MCP error details** (AUD3-F04):

   | Case | MCP result | Text (meaning) | `options` |
   | --- | --- | --- | --- |
   | Tomorrow's forecast missing (default request) | `no_forecast`, `details.requested = "tomorrow"` | "No forecast for tomorrow (`today_local` + 1) is published." If `details.latest_available` exists, name its day and say it is archived | hypothetical scenario; **only if `latest_available` exists:** "latest archived run (<day>), explicitly labelled as archived" |
   | Explicit date missing | `no_forecast`, `details.requested_date` | "No forecast run exists for <date>." Never phrased as tomorrow | another date from the available runs (from `latest_available` / `describe_layer`); hypothetical scenario |
   | Unknown run id | `no_forecast`, `details.requested_run_id` | "No forecast run with this identifier exists." | list available runs (`describe_layer`); hypothetical scenario |
   | Date and run id name different days | `invalid_input`, `details.run_forecast_day` | "This run is for <run_forecast_day>, not <requested_date>." | `clarify`: the run's day, or the requested date |
   | Malformed date | `invalid_input` | "The date is not valid (YYYY-MM-DD)." | `clarify` |

   An archived run or a scenario is always offered as a clearly labelled alternative, never as tomorrow's forecast.

4. **`technical.forecast`** (required whenever forecast rain was used), copied from `technical.forecast_freshness` and the rain block:
   - `rain_mode` = `forecast`;
   - `run_id`, `forecast_day`, `targets_tomorrow`, `freshness_status`;
   - `model_run_utc`, `published_utc`, `model_age_hours`;
   - `provider` {`status`, `latest_run_utc`, `checked_utc`};
   - `last_successful_refresh`, `refresh_status`, `provenance_schema`.

   For scenarios: `technical.forecast = null` and `technical.scenario = {"rain_mode": "scenario", "scenario_mm": x}`. The text and the map title must say "سيناريو افتراضي — ليس توقعاً".
5. **`limitations` stays a list of Arabic sentences** for display. In addition, `technical.limitation_keys` lists the MCP keys for traceability. **Mandatory sentences:**
   - whenever `no_modelled_runoff` appears: "عدم وجود جريان في النموذج ليس ضماناً للسلامة";
   - whenever FHI and runoff appear together: the `static_vs_forecast` sentence;
   - for an archived run: the `archived_forecast` sentence;
   - for `provider_run_unverified`: its sentence.
6. **Never combined:** FHI class and runoff are separate columns and separate map styles. No combined score, colour or rank.
7. **`table`:** at most 323 rows (one per school); larger results are summarised with counts. Each table carries `units`; distances and areas are computed in EPSG:28191 (stated in `technical.crs`).
8. **`trace`:** one entry per MCP call: `{tool, arguments, status (ok / error code), result_summary, duration_ms}`; MCP `warnings` are copied into `result_summary`.
9. **`context`:**
   - `place_id`, `area` (descriptor), `radius_m`;
   - `rain_mode`, `run_id` (so follow-ups use the same run), `scenario_mm`;
   - `last_tool`.

   The agent keeps no other state between calls (answers Basmala's open point 1).
10. **Layers:**
    - the agent returns the selected point / polygon as a `study_area` layer (open point 2: yes);
    - the FHI raster stays a UI overlay;
    - all GeoJSON is in EPSG:4326.
11. **Clarification:** one question per turn, with ≤ 4 `options` (open point 3).
12. **Read-only:** the agent calls only the 13 read-only MCP tools. It never runs the refresh, never writes files, and never selects forecast files itself.
13. **MCP client environment (required, AUD2-F01 follow-up):** the agent starts the server over stdio with `env=src.model_cache.client_env()`. This forwards `SFR_MODEL_CACHE` = the model folder resolved in the agent's own process, plus `HF_HUB_OFFLINE=1`. It never relies on the server subprocess finding a model at its own platform default. A `search_documents` result `data_unavailable` (model or index missing) is reported as "document search unavailable", never as an empty literature result.
14. **Provider freshness warning:** `forecast_newer_model_run_exists` is given only when a newer model run can still replace the forecast (its day has not started). For an archived day, `provider.newer_run_applies_to_this_day = false` and no replacement is suggested.

## 6. Git checkpoint 1 (executed 15 Dec as commit `11d887a`)

Committed and pushed to `integration-2026-12-15` as `11d887a` (38 files, staged by name; author and committer Zaina; no AI co-author lines). The QGIS timestamp-only change was restored first. The commands used:

```
git switch integration-2026-12-15        # already the current branch
git add src/model_cache.py src/rag.py src/forecast_bundle.py src/refresh.py src/rain.py src/config.py src/schools.py \
        mcp_server/data.py mcp_server/responses.py mcp_server/server.py mcp_server/tools/library_tools.py \
        mcp_server/tools/school_tools.py mcp_server/tools/search_places.py \
        scripts/provision_rag_model.py scripts/refresh_forecast.py scripts/build_gazetteer.py \
        scripts/scheduling/install_refresh_task.ps1 \
        tests/test_pre_agent_stabilization.py tests/test_mcp_part_b.py tests/test_schools.py tests/test_mcp_data.py \
        tests/test_mcp_areas.py tests/test_mcp_point.py tests/test_mcp_search.py tests/test_gazetteer_f08.py \
        docs/PRE_AGENT_STABILIZATION.md docs/FORECAST_REFRESH.md docs/MCP_TOOLS.md docs/PROGRESS_REVIEW.md \
        docs/REQUIREMENTS_TRACEABILITY.md docs/MCP_PART_A_FIXES.md docs/MCP_PART_A_IMPLEMENTATION_LOG.md \
        docs/MCP_PART_B.md docs/PLAN.md docs/DATA_SOURCES.md docs/INTEGRATION_LOG_2026-12-15.md \
        docs/STAGE5_VALIDATION_2026-12-16.md .gitignore
git status --short                         # check: no data/, results/*ecmwf*2026121412*, PDFs, zip, .qgz
git commit -m "Pre-agent stabilization (AUD2-F01-F06, F12, F13): explicit model cache, transactional forecast publication with completion manifest and recovery, mandatory provenance (bundle_schema 2), pointer contract, freshness facts, scheduling proposal (not installed); 600/600 tests with the RAG model provisioned at the resolved cache; see docs/PRE_AGENT_STABILIZATION.md"
git push origin integration-2026-12-15
```

Left out on purpose:
- `tests/acceptance/qgis_reference.qgz` (timestamp only);
- the eight excluded items;
- the ZIP;
- the live screening CSV.

## 7. Readiness for Step 9.1 and remaining effort

**Backend ready for Step 9.1: yes, with three open conditions that do not block starting it.**
- The 13 tools are stable, read-only and verified over stdio.
- Forecast selection is transactional and reports its freshness.
- Errors and clarification states are uniform.

The three conditions:
1. Commit this checkpoint (Zaina).
2. Approve and install the scheduled task. Until then, refresh manually before demos.
3. Agree the H9 contract (§5) with Basmala.

**Remaining effort (estimate, hours of focused work):**

| Work | Hours |
| --- | --- |
| Step 9.1 agent: tool loop, status mapping, `context`, Arabic answers, mandatory limitations | 6–8 |
| H9 integration with the UI (F10 changes on Basmala's side, renames) | 3–4 (Basmala) + 1 (Zaina) |
| Acceptance tests 10.1–10.2 | 3–4 |
| RAG index rebuild + benchmark (F08 / F09) | 1–2 (Basmala) |
| Scheduling install + one observed scheduled run | 0.5 |
| Docs, slides, rehearsal 11.x | 4–6 |

Target Thursday 17 Dec: feasible for 9.1 + integration if the H9 contract is agreed on 16 Dec. Acceptance and slides then fall on 17–19 Dec, before the discussion on Sunday 20 Dec.

## 8. Independent-audit follow-up (Checkpoint 2, work date 15 Dec 2026)

**Context.** Codex's second audit raised AUD3-F01 to F04 and questioned the AUD2-F01 tests. They were verified before implementation (reproductions in isolated copies). Zaina approved this bounded correction stage, so no broad redesign was done.

**Dates.** All work and every test run below were done on 15 Dec 2026 (Asia/Hebron). Forecast target days in the fixtures are 12 Dec 2026 (fake provider). The live published forecast is still the run of 15 Dec 00 UTC for **16 Dec**. No live forecast was published, regenerated or damaged in this stage.

### AUD2-F01 follow-up: FastEmbed portability and test design
- **Confirmed root cause:** a test-design defect plus an environment prerequisite. It was not a defect in the production code.
  - Three stdio tests assumed that the server subprocess's *own* platform default holds the model. One "forwarding" test even forwarded `platform_default()` instead of the folder the parent had resolved.
  - In a sandbox whose platform default is another folder, those tests fail, although forwarding the resolved folder works. This is Codex's 597 + 3 pattern.
  - With no model anywhere, the RAG tests fail genuinely. This is Codex's 11 failures.
- **Change:**
  - `src/model_cache.client_env()` builds the client `env` block: `SFR_MODEL_CACHE` = the folder resolved in the client process, and `HF_HUB_OFFLINE=1`. Forwarding is now the documented MCP client contract (`docs/MCP_TOOLS.md`, H9 item 13).
  - The stdio tests use that contract.
  - The zero-configuration test is now an explicit **deployment-only check** (marker `deployment`). It is skipped with a "DEPLOYMENT PREREQUISITE ABSENT" reason only when no model is at the platform default.
  - The cache architecture, offline loading and structured errors are unchanged.
- **Files:** `src/model_cache.py`, `tests/test_mcp_part_b.py`, `pytest.ini`.
- **Tests:**
  - deterministic: `platformdirs` replaced, so they do not depend on any user folder;
  - `client_env` resolution order;
  - `load_embedder` passes the resolved folder with `local_files_only=True`, and gives a structured error without a path;
  - real offline stdio retrieval through `client_env`;
  - Codex's sandbox reproduced: the server's platform default is replaced by an empty folder. Forwarded: retrieval OK. Not forwarded: `data_unavailable`, and nothing downloaded.
- **Result:** all pass in Zaina's environment, and the deployment check ran and passed. With an empty `SFR_MODEL_CACHE` + `HF_HUB_OFFLINE=1`, 11 tests fail, all of which need the model: 5 `test_rag`, 2 document tests, the in-process 13-tool test, 3 stdio retrieval tests. That is the intended behaviour: retrieval cannot be verified without the model, so these tests are not skipped.
- **Remaining limitation:** a machine without a provisioned model cannot pass the RAG tests (by design).

### AUD3-F01: exact local forecast day
- **Confirmed root cause:** `_check_window` checked the start (local midnight) and `end - start == window_hours`, but never that the end is the next local midnight. Wrong 23 h / 25 h / 24 h windows were therefore accepted.
- **Change:** start **and** end must equal `src.rain.local_day_window(day, tz)` for the declared time zone (the function gained an optional `tz`, default Asia/Hebron). `window_hours` must equal their difference.
- **Files:** `src/forecast_bundle.py`, `src/rain.py`.
- **Tests (`tests/test_audit_followup.py`):**
  - the transition days are found from the tz database (23 h and 25 h in 2026);
  - accepted: an ordinary day and the genuine 23 h and 25 h days;
  - refused:
    - Codex's case (23 h ending 21Z);
    - 23 h / 25 h windows on an ordinary day;
    - 24 h windows on both transition days;
    - a shifted end, wrong hours, a shifted start;
  - all 4 valid live bundles still pass and their windows equal `local_day_window`.
- **Result:** pass.
- **Remaining limitation:** none known.

### AUD3-F02: completion-manifest contract
- **Confirmed root cause:** `check_completion` required only the 4 core roles. It did not tie `screening` to the screening files, did not require the archive entry, and checked neither paths nor checksum formats. A hand-made core-only manifest was served, and the next refresh then crashed with `KeyError` (`refresh.py`, archive entry).
- **Change:**
  - **`read_manifest` (structure):** one JSON object without duplicate keys; schema 2; `complete`; identity equal to R's metadata; a boolean `screening`.
  - **Roles:** all 7 required roles (4 core + 3 point); no unknown role; both screening roles ⇔ `screening = true`.
  - **Entries:** safe relative paths with the role's own file name and unique files; integer sizes and 64-hex SHA-256.
  - **Archive:** exactly one `archive_run` entry naming R's archived download.
  - **`completion_state` (contents):** sizes and checksums, plus the archived download's `manifest.json` SHA-256 and every raw batch it declares.
  - `write_completion` refuses to write a manifest the reader would refuse.
  - The refresh guards a missing archive entry with a classified `BundleError`.
  - A damaged (non-GeoTIFF) raster is now a `BundleError`, not an uncaught `RasterioIOError`.
  - The reader reports a published bundle that lost a raster.
  - Legacy bundles are unchanged.
- **Files:** `src/forecast_bundle.py`, `src/refresh.py`, `mcp_server/data.py`.
- **Tests:**
  - the live-format fixture manifest passes;
  - each missing required role is refused;
  - Codex's core-only manifest is refused, and the next refresh does not crash (it is quarantined and the run republished);
  - 13 malformed or inconsistent cases are refused;
  - duplicate keys, a missing raw batch, writer refusals and the restore guard are covered.
- **Result:** pass. The live 15 Dec 00 UTC manifest passes the stricter contract unchanged.
- **Remaining limitation:** none known.

### AUD3-F03: recovery of damaged published bundles
- **Confirmed root cause (broader than reported):** any damage after publication made the bundle invisible, which is correct. But `recover_partial` skipped bundles that have a manifest, so the next refresh of the same run hit "already published files would be overwritten" every hour, without end.
- **Change:** `classify_bundle` and `recover_damaged` in `src/refresh.py`. The states and actions are described in `docs/FORECAST_REFRESH.md` §1.3:
  - `complete`;
  - `screening_damaged` → rebuilt from the published R/Q;
  - `core_damaged` → rebuilt only from an intact archived download of the same run, and only if it reproduces every surviving published file. Otherwise the whole bundle is quarantined and the limitation reported;
  - `manifest_invalid` → quarantined;
  - `rule_violation` → left in place.

  The manifest is always rewritten last; quarantine is a move, never a delete. A definitive failure frees the destination, so the refresh is never blocked for ever. A transient failure leaves the bundle in place and is retried. Readers stay strict.

  **Design note:** rebuilt rasters cannot be byte-identical, because `write_raster` stamps `created_utc` and `git_commit`. Equivalence is therefore checked on values, grid and all other metadata, and the manifest records the new checksums with `repaired_utc`.
- **Files:** `src/refresh.py`, `src/forecast_bundle.py`, `mcp_server/data.py`, `docs/FORECAST_REFRESH.md`.
- **Tests:** isolated fixtures with a fake provider and fake screening.
  - **Repair cases:** 9 damage cases (missing screening CSV, missing GeoPackage, changed CSV, corrupted R, missing Q, altered Q provenance, altered R provenance, missing points, core + screening damaged). In each, readers refuse the bundle; the refresh repairs it to `up_to_date`; the run_id is the same; core files are equivalent to the originals; damaged originals are in quarantine; a second refresh is clean.
  - **Archive and rebuild failures:**
    - damaged archive → quarantined, not rebuilt; republished from a new download with a new, reported run_id;
    - a rebuild that differs (altered raw answers) → not substituted;
    - an invalid manifest → quarantined.
  - **Other recovery paths:**
    - rule violation → left in place;
    - failed screening repair → reported, then repaired on the next attempt;
    - crashes during core and screening recovery → invisible, then completed by the next refresh;
    - another valid bundle of the same day stays served and byte-unchanged.
- **Result:** pass.
- **Remaining limitations:** damaged legacy bundles are never repaired. An interrupted quarantine of a definitively damaged bundle is finished by the next refresh as an interrupted publication, which also moves its archived download into quarantine (moved, not deleted).

### AUD3-F04: H9 `no_forecast` mapping
- **Confirmed root cause:** the H9 table (§5) described every `no_forecast` as "no forecast for tomorrow". The server's details actually distinguish tomorrow / explicit date / unknown run id, and use `invalid_input` for contradictory or malformed input.
- **Change:** §5 now maps by `error.details`, with options. The archived-run option is offered only when `latest_available` exists, and always clearly labelled; a scenario is always labelled. No code change was needed.
- **Tests:** `test_no_forecast_details_distinguish_the_h9_cases` pins the details the mapping relies on.
- **Remaining limitation:** final agreement with Basmala is pending.

### Archived-run provider warning (found during verification, not raised by Codex)
- **Root cause:** `forecast_newer_model_run_exists` was emitted for any run older than the provider's newest run, including an explicitly requested historical day that no newer run can cover.
- **Change:**
  - `provider.newer_run_applies_to_this_day` is true only when the day has not started (`tomorrow` / `later`);
  - the warning is emitted only then;
  - an explanatory `note` is given otherwise.
- **Files:** `mcp_server/data.py`, `docs/MCP_TOOLS.md`, H9 item 14.
- **Tests:** an archived run has no warning, `applies = false`, and the note is given; tomorrow's run still has the warning.
- **Result:** pass.

### AUD2-F11: setup guide
`docs/SETUP_GUIDE.md` (new) covers:
- Python and venv, pinned dependencies;
- the data layout and private handoff;
- derived layers, PCBS, the RAG corpus and index;
- model provisioning and cache configuration;
- the MCP server and the client contract;
- the forecast refresh;
- scheduling (clearly marked **not installed**);
- tests and their prerequisites;
- offline and missing-data behaviour.

The agent, UI, acceptance and scheduling-installation sections are placeholders. Basmala's RAG and UI steps are referenced, not changed.

### Verification of this stage (15 Dec 2026, Zaina's machine)

| Check | Result |
| --- | --- |
| Focused: `test_audit_followup.py` | 51 passed |
| Focused: forecast and MCP-data suites (`test_audit_followup`, `test_pre_agent_stabilization`, `test_refresh`, `test_forecast_bundle`, `test_mcp_data`) | 206 passed |
| **Full suite** (model provisioned at the resolved cache; no cache variables in the shell) | **656 collected: 656 passed, 0 failed, 0 skipped, 0 warnings**; the deployment check ran and passed |
| Controlled: empty `SFR_MODEL_CACHE` + `HF_HUB_OFFLINE=1` | 645 passed, 11 failed (all need the model, listed above), 0 skipped; nothing downloaded |
| Real offline stdio retrieval with the forwarded resolved cache | pass (`search_documents` with page citation) |
| Server platform default replaced by an empty folder | forwarded: OK; not forwarded: `data_unavailable` |
| 13 MCP tools registered, read-only (in-process and stdio) | pass |
| Live bundles (read-only check) | 4 valid runs (3 legacy, 1 schema 2), no problems; every window equals `local_day_window` |
| Scientific references | Q = `scs_runoff(R, S)`: max \|ΔQ\| = 0 for all 4 forecast bundles, identical NaN masks; scenarios ≤ 1.9e-6 (float32 storage); QGIS Q80 difference 0, Ia 3.1e-6 |
| School screening | 12 Dec and both 16 Dec tables plus the 3 scenarios reproduced: 323 rows, same columns, 0 differences |
| Live files | no rain/runoff/screening/pointer/status file written since the 11:45 UTC refresh; `_refresh_staging` empty; no quarantine created |

**What the results do and do not show:** they hold for an environment with the private data, the RAG index and a provisioned model, which are the prerequisites in `docs/SETUP_GUIDE.md` §7. They are not an unconditional guarantee for other deployments.

**Readiness:** the confirmed findings are closed. Step 9.1 can start once the LLM provider and the final agent architecture are approved. Scheduling can now be considered for approval, since the recovery corrections are verified.
