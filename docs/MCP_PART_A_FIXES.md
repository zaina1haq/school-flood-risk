# MCP Part A — corrections of the independent review (Stage 4, 15 Dec 2026)

**Branch:** `integration-2026-12-15`, starting from the protected checkpoint `ca55cf2` (integration of PR #9 with MCP Part A `017e50b`). The changes are **in the working tree, not committed**: Zaina runs every Git command.
**Authorised by:** Zaina, 15 Dec (Stage 4). Decisions applied: F01 shared forecast-bundle validator; F04 layer-specific coverage; F07 "< 0.001 mm" display (presentation only); F10.12 `internal_error`; F08 data part deferred until Basmala's PCBS files arrive.
**Unchanged:** branches `zaina`, `main`, `backup/zaina-partA-2026-12-15`; Basmala's UI commit `a524aaf` is not integrated.
**Scientific method unchanged:** EPSG:28191, 100 m master grid, cell-centre rule; dry-soil S; FHI breaks 3.77 / 4.63 / 5.13 / 5.65 after rounding to 2 decimals (a value on a break goes to the lower class); SCS-CN with Ia = 0.2 S; NoData never 0; I1 = school cell, I2 = 250 m (21 cells) / 500 m (81 cells), no I3, no routing; FHI and runoff never combined; `runoff_status` (T13, Q > 0) unchanged; forecast ≠ scenario; ECMWF IFS via Open-Meteo; tomorrow = next Asia/Hebron local day (23 / 24 / 25 h); rain stamped T is the total of the preceding hour. No new threshold, weight or probability was introduced.

---

## 1. Summary

| Finding | Severity (review) | Result |
| --- | --- | --- |
| F01 mixed R and Q forecasts | critical | ✅ fixed: shared validator `src/forecast_bundle.py`, used by the MCP server and by `screening_for_run` |
| F02 contradictory `forecast_date` / `run_id` | high | ✅ fixed: `invalid_input` |
| F03 duplicate time stamp hiding a missing hour | high | ✅ fixed: exact hourly stamps required |
| F04 FHI and S coverage coupled | medium–high | ✅ fixed: layer-specific coverage |
| F05 unclear percentage denominators | medium–high | ✅ fixed: every percentage names its base; geometric / cell / outside-grid areas separated |
| F06 school counts of the displayed subset only | medium | ✅ fixed: `all_results_summary` + `displayed_results_summary` |
| F07 small positive runoff shown as 0 | medium | ✅ fixed: full precision in `technical`, "< 0.001 mm" in `simple` |
| F08 geocoding and locality boundaries | — | ✅ completed 16 Dec: PCBS data verified; 92 of the 98 unlocated localities get a point inside their PCBS polygon (Nablus 26 / 26); 6 stay unlocated (`docs/STAGE5_VALIDATION_2026-12-16.md` §2) |
| F09 inconsistent search counts | — | ✅ fixed: exact / variant / approximate / displayed / truncated counts, `match_quality` |
| F10 (15 items) | various | ✅ 14 fixed or confirmed; F10.9 already fixed in B3 |

**Tests (15 Dec, end of Stage 4, `.venv`, Python 3.13):** 444 collected — **428 passed, 0 failed, 16 skipped**. The 16 skipped tests are 10 PCBS tests ("PCBS files not built") and 6 RAG tests ("RAG index or fastembed not available": fastembed is now installed, the index is not on this machine). **Skipped is not passed:** the integrated baseline stays *provisionally validated* until these tests run with Basmala's data. Before Stage 4: 353 collected, 337 passed, 16 skipped. New or changed tests: +91 (`test_forecast_bundle.py` 15, `test_mcp_data.py` +14, `test_rain.py` +13, `test_schools.py` +2, `test_mcp_stage4_fixes.py` 47) and 8 existing tests updated to the corrected contract (listed in §4).

**Evidence of "before":** the reproductions of the independent review (cases quoted in each finding) and reading the code at `ca55cf2`. The new tests were not run against `ca55cf2` itself, because that would need a Git checkout, which this stage does not do.

---

## 2. Findings

### F01 — Mixed rainfall and runoff forecasts (critical)

- **Original behaviour:** a pointer naming the 12 Dec rain and the 13 Dec runoff was accepted (review reproduction). `mcp_server/data.py` paired R and Q by file name and pointer fields only; the runoff metadata was not compared with the rain metadata; a missing rain metadata file was rebuilt from the pointer's fields. `src/schools.py::screening_for_run` checked only `R_source` and only when a Q metadata file existed.
- **Root cause:** no single definition of "these R and Q belong to the same forecast"; two separate partial checks (MCP and screening).
- **Correction:** new `src/forecast_bundle.py` (approved: one shared validator instead of two). `validate_bundle(r_path, q_path)`:
  1. both rasters exist; both on the master grid (size, transform) in EPSG:28191 (strict CRS rule of F10.6) — read from the profile only;
  2. forecast (not `TEST_` scenario): both metadata files must exist and be readable; Q's `R_source` must name this R file; both must give `window_local_date`; every provenance field present in both — `run_id`, `model`, `init_utc`, `window_local_date`, `window_start_utc`, `window_end_utc`, `window_hours`, `timezone` — must be equal (Q has no `run_id` / `timezone`; they are compared when present);
  3. scenario: R and Q names must have the same suffix (`TEST_wb_R_uniform80` ↔ `TEST_wb_Q_uniform80`); a mixed scenario / forecast pair is refused; `R_source` is checked if present;
  4. returns kind, day, run id, init time, model, both metadata and the file identities (for the cache, F10.4).
  `mcp_server/data.py`: discovery and the pointer both go through `_run_from_bundle`; inconsistent runs are skipped with a reason (F10.1); the pointer never fills in missing metadata (F10.2). `src/schools.py::screening_for_run` calls the same validator first and takes `window_local_date` from it.
- **Files / functions:** `src/forecast_bundle.py` (new: `validate_bundle`, `bundle_kind`, `read_sidecar`, `file_identity`, `BundleError`); `mcp_server/data.py` (`_run_from_bundle`, `discover_runs`, `read_pointer`, `ForecastRun.file_key`); `src/schools.py` (`screening_for_run`).
- **Tests:** `tests/test_forecast_bundle.py` (consistent bundle passes; 7 kinds of provenance disagreement refused; missing / unreadable metadata; `R_source` and day required; off-grid; other CRS refused; scenario names; the real project bundles pass); `tests/test_mcp_data.py::test_f01_*` (pointer with R of 12 Dec and Q of 13 Dec refused; discovery skips such a run; Q metadata disagreeing with R refused); `tests/test_schools.py::test_screening_for_run_refuses_runoff_without_metadata`, `…_rain_and_runoff_of_different_days`.
- **Before → after:** mixed pair used → refused with a reason (`forecast_pointer_invalid` / `skipped_runs`; `BundleError` in screening).
- **Scientific implications:** none on values; it prevents a result made from two different forecasts. Checked read-only: the four existing screening tables (uniform 50 / 80 / 100 mm and the 12 Dec forecast) are reproduced **with 0 cell differences** through the new path; the 12 and 13 Dec forecast bundles pass.
- **Compatibility (for Basmala, see §3):** signature and return value of `screening_for_run` unchanged; stricter input checks.
- **Remaining limitations:** the validator checks consistency, not correctness of the forecast itself; Step 8.2 must write both metadata files (it will use the same validator).
- **Result:** fixed.

### F02 — Conflicting forecast date and run id (high)

- **Original behaviour:** `forecast_date="2026-12-12"` with the run id of the 13 Dec run returned the 13 Dec forecast (run id silently took precedence). Malformed dates were not checked strictly.
- **Root cause:** `select_forecast` looked up `run_id` first and ignored `forecast_date`.
- **Correction:** `select_forecast` checks `forecast_date` as a real calendar date (`date.fromisoformat` round trip, `YYYY-MM-DD`), refuses an empty `run_id`, and refuses `run_id` + `forecast_date` naming different days: `invalid_input` "run_id and forecast_date name different days" (`rain_context` passes it on as a structured error). Compatible pairs are accepted.
- **Files:** `mcp_server/data.py` (`_valid_date`, `select_forecast`, `rain_context`); tool descriptions (`server.py`, F10.15).
- **Tests:** `tests/test_mcp_data.py::test_f02_contradictory_or_malformed_forecast_requests` (5 cases: contradictory pair, `12/12/2026`, `tomorrow`, `2026-02-30`, empty run id), `test_f02_compatible_date_and_run_id_are_accepted`.
- **Scientific / compatibility implications:** none on values; clients that sent contradictory values now get `invalid_input`.
- **Result:** fixed.

### F03 — Duplicate time stamps replacing missing hours (high)

- **Original behaviour:** 24 values whose stamps had 23 unique hours (one missing hour replaced by a duplicate) gave 24.0 mm: `window_sum` counted values in the window instead of checking the stamps.
- **Root cause:** count-based completeness check.
- **Correction:** `src/rain.py::window_problem(times, values, start, end)` returns the reason why the series cannot give the window total, or None: lengths equal; stamps readable (`%Y-%m-%dT%H:%M`, Open-Meteo format); no duplicate stamp anywhere; the stamps in (start, end] are **exactly** start + 1 h … end, hourly (reports how many are missing / unexpected); values in the window finite and ≥ 0. `window_sum` returns NaN (→ NoData, never 0) unless the series passes. The preceding-hour convention, the (start, end] window and the local-day definition (23 / 24 / 25 h) are unchanged.
- **Files:** `src/rain.py` (`window_problem`, `window_sum`).
- **Tests:** `tests/test_rain.py::test_f03_*` (13): duplicate hiding a missing hour; missing hour; shifted stamp (1 missing, 1 unexpected); NaN, None, text, infinity, negative value; bad values outside the window ignored; start excluded / end included; unreadable stamp, length mismatch; 23 h (28 Mar), 25 h (24 Oct) and 24 h days need exactly their hours.
- **Before → after:** 24.0 → NaN with reason "duplicate time stamps".
- **Scientific implications:** none for valid data. Checked read-only: the three archived Open-Meteo runs (`ecmwf_ifs_2026121106_req20261211T1405Z`, `…T1540Z`, `ecmwf_ifs_2026121206_req20261212T1220Z`) rebuild **identically** (121 points each, R equal to the stored point tables, no problem reported, no NaN point).
- **Result:** fixed.

### F04 — Coupled FHI and S coverage (medium–high)

- **Original behaviour:** every area tool counted as valid only the cells where S **and** FHI both have data. Cells with S but no FHI (1,610) or FHI but no S (166) made an area "outside coverage" even when the tool needed only the available layer (review: x = 171511, y = 217188.375, S = 212, no FHI; x = 167211, y = 214188.375, FHI 5.57, no S → `outside_coverage`).
- **Root cause:** one shared `valid_mask()` = S & FHI used for every tool.
- **Correction (approved policy):** `mcp_server/areas.py::coverage(area, layer)` with `layer` = `fhi` (area_by_class), `runoff` (S; runoff_scenario, then R and Q), `any` (S or FHI; resolve_study_area). Both layers are always reported (`layers` / `coverage_by_layer`, `fhi_coverage_pct`, `soil_coverage_pct`). `require_coverage`: no cell with any flood data → `outside_coverage`; cells in the study area but none with the needed layer → `no_data` (layer named, NoData never 0); some → `partial_coverage`. `valid_mask()` (S & FHI) is kept only as an explicit intersection mask. `area_by_class` has a guard for zero valid cells.
- **Files:** `mcp_server/areas.py` (`COVERAGE_LAYERS`, `layer_mask`, `coverage`, `require_coverage`), `mcp_server/tools/area_tools.py` (`_prepare(…, layer)`), `mcp_server/tools/study_area.py` (`area_summary`, message).
- **Tests:** `tests/test_mcp_stage4_fixes.py::test_f04_*` (S-only cell: runoff works, FHI → `no_data`; FHI-only cell: class 4 works, runoff → `no_data`; mixed 400 m area: FHI 58.33 % vs S 61.11 %, each tool's headline is its own layer; Gaza still `outside_coverage`; study area FHI 562,026 / S 563,470 / union 563,636; masks not coupled; FHI class mask = FHI mask).
- **Before → after:** S-only cell: `area_by_class` `outside_coverage` → `no_data`; `runoff_scenario` `outside_coverage` → result. Whole study area: valid cells 561,860 (S & FHI) → 563,636 (S or FHI), with both layers listed and warnings `fhi_nodata_cells_in_area`, `soil_nodata_cells_in_area` instead of `partial_coverage`.
- **Scientific implications:** none on any value; only which cells are refused. FHI and runoff stay separate (no joint mask is used for a joint score).
- **Compatibility:** `technical.valid_cells` / `simple.data_coverage_pct` now mean "cells valid for this tool's layer" (`coverage_layer` says which). Nablus is unchanged (60,507 = 60,507 for every layer).
- **Result:** fixed.

### F05 — Unclear percentage denominators (medium–high)

- **Original behaviour:** `runoff_scenario` gave `pct_of_area_with_runoff` computed over valid cells but described as "% of <area>"; the cells without data were silently left out; `area_by_class` said "% of the area" for a share of the cells with FHI; the geometric area, the cell area and the part outside the grid were not separated.
- **Root cause:** one implicit denominator (valid cells) under area-wide wording.
- **Correction:** every percentage names its base: `pct_of_valid_area_with_runoff` (of cells with R, S, Q; replaces `pct_of_area_with_runoff`), `pct_of_whole_area_with_runoff` (of all the area's cells), `pct_of_area_with_data`; `valid_area_km2`, `nodata_area_km2`, NoData cells split into outside the study area / inside it; `area_by_class` likewise (`pct_of_valid_area` = of the cells with FHI). Areas: `area_km2` (whole 100 m cells, cell-centre rule), `area_geometry_km2` (exact shape), `area_geometry_outside_grid_km2` (part of the shape outside the grid), `area_rule` text. Messages say "of the cells with data" and, when data are missing, "the other … km² have no data, so runoff there is unknown (not zero)". The validated `src.runoff.runoff_summary` is unchanged.
- **Files:** `mcp_server/areas.py` (`coverage`, `_grid_box`), `mcp_server/tools/area_tools.py`, `mcp_server/tools/study_area.py`, `docs/MCP_TOOLS.md`.
- **Tests:** `tests/test_mcp_stage4_fixes.py::test_f05_*` — Nablus (100 % data: valid and whole shares agree; mean Q 0.849979 / 6.566419 / 13.102488 mm at 50 / 80 / 100 mm unchanged); a 3 km square across the northern grid edge (9 km² drawn, 4.984875 km² outside the grid, 390 cells = 3.9 km², 184 with data = 47.18 %; whole-area share < valid-area share; "unknown (not zero)" in English and Arabic); partial `area_by_class`; 250 m circle 0.196 km² vs 21 cells 0.21 km²; within / beyond school blocks with their own denominators.
- **Course requirement:** M2g "% of the area with data, area without data / outside the grid" is now met as written.
- **Scientific implications:** none on values (same cells, same Q); wording and extra fields only.
- **Compatibility:** `simple.pct_of_area_with_runoff` was **renamed** (the UI must read `pct_of_valid_area_with_runoff`); the within / beyond blocks now use the same names; `mean_runoff_mm` / `max_runoff_mm` in `simple` use 3 decimals (F07).
- **Result:** fixed.

### F06 — School statistics limited to the displayed results (medium)

- **Original behaviour:** within 5,000 m of NBL-1145 with `limit=5`: 172 schools found, 5 shown, and the FHI-class and runoff-status counts summed to 5 under unscoped names (`group.by_fhi_class`, `group.by_runoff_status`).
- **Root cause:** counts built from the displayed rows; the values of the other schools were never computed.
- **Correction:** `cell_report` is computed for every school found; `simple.group` = `schools_found`, `schools_shown`, `truncated`, `all_results_summary` (all found, with `scope` text in English and Arabic) and `displayed_results_summary` (listed schools only, with `scope`); the unscoped counts were removed. The message says "the N nearest are listed" when truncated. Counts only, no score.
- **Files:** `mcp_server/tools/schools_near.py`.
- **Tests:** `test_f06_all_and_displayed_summaries_are_separate` (172 / 5; sums 172 and 5; no unscoped counts; warning `more_results_not_shown`), `test_f06_all_results_summary_matches_a_full_listing`; updated `tests/test_mcp_schools.py::test_group_counts_add_up_and_are_counts_only`.
- **Compatibility:** `group.by_fhi_class` / `group.by_runoff_status` moved into the two summaries (UI).
- **Result:** fixed.

### F07 — Very small positive runoff shown as 0 (medium)

- **Original behaviour:** NBL-1145 at 18.1 mm: S 90, Ia 18, Q ≈ 0.000111 mm, status `runoff_at_school`, but `runoff_mm = 0.0` (rounded to 3 decimals). The same in `schools_near` and in the area means / maxima (2 decimals).
- **Root cause:** rounding for display applied to the only value given.
- **Correction (approved: presentation only, not a threshold):** `mcp_server/responses.py::mm_value` (3 decimals, but a positive value below 0.001 is kept exact, never rounded to 0) and `mm_display` ("0 mm", "< 0.001 mm" / "< 0.001 مم", "25.289 mm"). `technical` keeps full precision: `cell_report` no longer rounds R, S, Ia, R − Ia, Q and the I2 means / maxima. `simple` adds `runoff_display` (`point_query`, `schools_near`), `mean_runoff_display`, `max_runoff_display` (`runoff_scenario`); the status sentence uses the display. Status logic (Q > 0) unchanged.
- **Files:** `mcp_server/responses.py`, `mcp_server/tools/point_query.py`, `schools_near.py`, `area_tools.py`.
- **Tests:** `test_f07_*` (helper; NBL-1145 at 18.1 mm: Q ≈ 0.000111 > 0, status `runoff_at_school`, display "< 0.001 mm"; 80 mm reference FHI 6.99 / class 5 / Q 25.289474 kept; schools and area display); updated QGIS reference assertions in `test_mcp_point.py` and `test_mcp_server.py` (exact float32 values compared at the QGIS precision).
- **Compatibility:** technical numbers now carry the stored float32 values (e.g. R 0.4000000059604645 instead of 0.4); a client that compared exact rounded values must round itself.
- **Result:** fixed.

### F08 — Geocoding and locality boundaries (completed 16 Dec; data part was deferred on 15 Dec)

- **Status:** the review asked to verify Basmala's PCBS locality polygons and crosswalk first (source, date, licence, CRS, unique / duplicate codes, join cardinality, missing / invalid geometry, coverage, names, meaning of the boundaries, compatibility with the MoE codes, whether the 422 matching codes have usable geometry, how many of the 98 unlocated localities can be resolved). **The files have not been received** (`data/raw/pcbs/*`, `data/processed/pcbs/*` are absent on this machine), so none of these checks can run. Nothing was matched by hand; no coordinate, code, polygon or alias was invented.
- **Done now (code side, F09):** search results say how certain each match is (`match_quality`), so unlocated localities (e.g. بيتا, resolved to a locality "without a verified location") are not confused with located places.
- **Completed 16 Dec** (full record: `docs/STAGE5_VALIDATION_2026-12-16.md` §1.3 and §2):
  - The PCBS polygons and crosswalk were verified (no licence stated; 613 valid polygons in EPSG:28191; unique 8-digit codes; 422 of 422 MoE codes match; `import_pcbs.py` reproducible).
  - `scripts/build_gazetteer.py` gives a locality the GeoNames rule could not place a `pcbs_polygon_representative_point`, by code and only when one of its own schools lies inside the polygon. The point is inside the boundary; it is not the town centre.
  - West Bank: 416 of 422 located (324 GeoNames + 92 PCBS); 6 unlocated. Nablus: 26 of 26 (23 + 3).
  - New columns `location_method`, `location_check`, `name_en_source`; new source `pcbs_localities`.
  - English "Beita" is now ambiguous (PCBS locality vs a GeoNames place).
  - Tests: `tests/test_gazetteer_f08.py` (8); the unlocated-locality examples now use بيت عنون.
  - The Wikipedia value checks are now cited from the official PCBS layer (decision 3).
  - Using the polygons as **analysis areas** is still Zaina's decision and was not done.
- **Plan of 15 Dec (done):** when the PCBS files arrive — run the checks above, re-run the 10 skipped PCBS tests, replace the Wikipedia value checks with official PCBS sources (decision 3), then decide (Zaina) whether verified locality polygons enter the gazetteer as a separate kind (polygon ≠ centroid ≠ populated-place point).

### F09 — Inconsistent search-result counts

- **Original behaviour:** `n_found` counted every candidate, including the lower-quality ones that are intentionally hidden when an exact match resolves the place: نابلس 2 / 2, بيتا 6 found / 1 shown, حوارة 6 / 3, Beita 14 / 1; `more_results_not_shown` was raised in those cases although nothing of the displayed kind was cut.
- **Root cause:** one total for two different lists (exact matches displayed, all candidates counted).
- **Correction:** `gazetteer.search` returns `counts`: `n_exact` (equal after normalisation), `n_variant` (same transliteration skeleton), `n_approximate` (prefix, word, fuzzy), `n_candidates`, `n_displayed`, `truncated` (displayed kind cut by `limit`), `n_not_displayed_lower_quality`, `displayed_scope`; each match has `match_quality`. `search_places` exposes them (and drops `n_found`); `more_results_not_shown` only when `truncated`. The matching rules themselves are unchanged.
- **Files:** `mcp_server/gazetteer.py` (`MATCH_QUALITY`, `search`), `mcp_server/tools/search_places.py`.
- **Tests:** `test_f09_*` (the four review examples: exact 2 / 1 / 3 / 1, candidates 2 / 6 / 6 / 14, displayed 2 / 1 / 3 / 1, not truncated; `limit=1` for نابلس → truncated + warning; "Beitaa" → only variant / approximate, all uncertain).
- **Compatibility:** `simple.n_found` removed (use `n_candidates` / `n_displayed`).
- **Result:** fixed.

### F10 — Additional reliability and integration findings

| # | Finding | Root cause | Correction | Tests | Result |
| --- | --- | --- | --- | --- | --- |
| 1 | Corrupt forecast metadata could stop the discovery of the other runs | one exception aborted the loop | `discover_runs` catches each run's error, skips it and records the reason (`skipped_runs`, warning `forecast_runs_skipped`) | `test_f10_1_corrupt_metadata_does_not_hide_the_other_runs` | ✅ |
| 2 | Missing metadata silently rebuilt from pointer fields | pointer used as a source of provenance | pointer must agree with the metadata (day and run id); missing R / Q metadata → pointer invalid | `test_f10_2_pointer_without_rain_metadata_is_not_reconstructed`, `test_f10_2_pointer_run_id_must_match_the_metadata` | ✅ |
| 3 | `latest_available` wrong when an older pointer exists | pointer run listed first | runs sorted by (day, init time); `latest_available` = newest | `test_f10_3_latest_available_is_the_newest_run_even_with_an_older_pointer` | ✅ |
| 4 | Cache identity / invalidation | key = run id + mtime | key = file identities (resolved path, mtime in ns, size) of R and Q; older entries of the same paths dropped | `test_cache_reloads_when_the_pointer_changes_or_a_file_is_rewritten` (updated) | ✅ |
| 5 | Different paths with the same run id / mtime | same cause | same correction (paths are part of the key) | `test_f10_5_same_run_id_in_two_folders_gets_two_cache_entries` | ✅ |
| 6 | `src/grid.py` assigned EPSG:28191 before checking the file's CRS | unconditional relabel in `read_raster` | `checked_crs`: no CRS or a LOCAL_CS (unnamed) CRS → EPSG:28191 assigned; EPSG:28191 → kept; any other real CRS (e.g. 4326, 2039, 32636) → `ValueError`, never relabelled; `raster_profile` (profile only) uses the same rule | `tests/test_forecast_bundle.py::test_crs_rule_assigns_only_when_the_file_has_no_real_crs`, `test_raster_in_another_crs_is_refused_not_relabelled`; `tests/test_grid.py` | ✅ |
| 7 | Known CRS exception of the original source rasters vs strict derived rasters | — | the exception is limited to files **without** a real CRS (the historical case of the source rasters, decision of Step 1.1 "EPSG:28191 assigned explicitly"); derived rasters with a real but different CRS are refused. All rasters on disk read as EPSG:28191 | as #6 | ✅ documented |
| 8 | Docs suggested an area descriptor can be passed to `schools_near` | docstring of `study_area.py` | docstring and `MCP_TOOLS.md` corrected; tool descriptions say "not an area descriptor" | `test_f10_8_and_15_descriptions_state_the_contracts` | ✅ |
| 9 | `status_250/500` vs `coverage_250/500` | H6 renamed the internal fields | fixed during the B3 integration (`point_query.cell_report`, 3 test lines); confirmed: the I2 `coverage_status` of all 323 schools equals the Step 5.1 tables | `tests/test_mcp_schools.py`, `tests/test_mcp_point.py` | ✅ (B3) |
| 10 | 12 documented tools vs 13 individual tools | `list_layers` / `describe_layer` share one plan row | PLAN, MCP_TOOLS, PROGRESS_REVIEW, traceability G11 now say 13 | — (documents) | ✅ |
| 11 | School-point vs school-cell-centre distances | not stated in the output | `distance_basis = "query_point_to_school_point"` per school and in `technical`, with `distance_basis_text`: the distance is to the MoE point; the values are those of the cell containing it; I2 is centred on that cell's centre | `test_f10_11_distance_basis_is_explicit` | ✅ |
| 12 | Missing datasets → unstructured exceptions | no last-resort handler | new error code `internal_error` (generic message; no exception text, traceback or path; logged on stderr); `@guarded` wrapper on all six tools in `server.py`: `DataUnavailable` / `GazetteerMissing` → `data_unavailable`, anything else → `internal_error`. Missing-data messages now give the path relative to the project folder (`responses.public_path`), not the user's home folder | `test_f10_12_*` (through the real MCP client: injected failure → `internal_error` with no secret / path / exception name; missing file → `data_unavailable` with `data/processed/…`; gazetteer message without the home path) | ✅ |
| 13 | Contradictory location inputs (silent precedence name > place_id > lat/lon > x/y) | first form found was used | more than one location form → `invalid_input` listing the forms (`point_query`, `schools_near`); an area point with lat/lon **and** x/y → `invalid_input` | `test_f10_13_*` (4 combinations × 2 tools; area point) | ✅ |
| 14 | Invalid geometries and CRS names | exact-string CRS match | `normalize_crs`: case and spaces ignored; `EPSG:4326`, `OGC:CRS84`, `CRS84` and the URN forms → EPSG:4326; `EPSG:28191` (+ URN) → EPSG:28191; anything else → `invalid_input` with the allowed list; self-crossing polygons still refused (not repaired) | `test_f10_14_*` (8 spellings accepted; 2039, 32636, free text, a number, empty refused; bow-tie refused) | ✅ |
| 15 | Descriptions that could mislead tool selection | descriptions predated the corrections | server instructions (items 5–7: denominators, all vs displayed, meaning of `no_data` / `outside_coverage` / `data_unavailable` / `internal_error`), argument descriptions (one location form; date + run id contract; CRS spellings) and the descriptions of `search_places`, `resolve_study_area`, `runoff_scenario`, `area_by_class`, `schools_near` updated | `test_f10_8_and_15_descriptions_state_the_contracts`; `tests/test_mcp_server.py` (schemas) | ✅ |

---

## 3. `screening_for_run` — change to coordinate with Basmala

**What changed (`src/schools.py`):** the function now starts with `bundle = validate_bundle(r_path, q_path)` (from `src/forecast_bundle.py`) and passes `bundle["window_local_date"]` to `screening_table`. Its own `R_source` check and metadata lookup were removed (the shared validator does both, more strictly). **Signature, return value and the 31 columns are unchanged.** The helper `_sidecar` is no longer used by `screening_for_run`; it was left in place for Basmala to remove or keep.

**What is now refused** (raises `BundleError`, a `ValueError`, with a readable reason):
1. a forecast Q without its metadata file, or whose metadata has no `R_source`, or whose `R_source` names another R file;
2. an R and a Q whose metadata give different days, runs, models, initialisation times or windows, or no `window_local_date`;
3. a raster that is off the master grid (as before) or that has a real CRS other than EPSG:28191 (before: relabelled silently);
4. a scenario pair whose names do not match (`TEST_wb_R_uniform80` with `TEST_wb_Q_uniform50`) or a scenario R with a forecast Q.
The pre-T11 rolling-window run `…_from2026121115_24h` has no local forecast day and is now refused; it has no screening table and the MCP server already ignored it.

**Checked (read-only, nothing written):** the four existing tables — `TEST_uniform50`, `TEST_uniform80`, `TEST_uniform100`, `ecmwf_ifs_2026121106_for20261212` — are reproduced with **0 cell differences** and identical columns; the 13 Dec bundle passes. Tests: Basmala's screening tests pass unchanged, plus two new tests in `tests/test_schools.py`.

**What Basmala needs to do:** nothing for the existing tables. For new runs: keep writing both metadata files (the pipeline already does) and use the same function; for hand-made test pairs, add the metadata or use the `TEST_` naming.

---

## 4. Existing tests changed to the corrected contract (not weakened)

| Test | Change | Reason |
| --- | --- | --- |
| `test_mcp_data.py::test_cache_reloads_…` | cache key compared as file identities | F10.4 |
| `test_mcp_areas.py::test_study_area_and_result_structure` | union 563,636 valid for `any`; FHI 562,026 and S 563,470 checked per layer; the two layer warnings | F04 |
| `test_mcp_area_tools.py::test_zero_runoff_is_not_called_safe` | `pct_of_valid_area_with_runoff` + `pct_of_whole_area_with_runoff` | F05 |
| `test_mcp_point.py` (3 tests) | exact float32 values compared at the QGIS precision (`approx`, 1e-6); Q 25.289474 and simple 25.289 | F07 |
| `test_mcp_schools.py::test_group_counts_…` | counts read from the two scoped summaries; all-results sums = schools found | F06 |
| `test_mcp_server.py::check` | exact Q + `runoff_display` "25.289 mm" | F07 |

---

## 5. Environment (authorised 15 Dec)

- Installed into the existing `.venv`: `fastembed==0.9.1`, `pypdf==6.17.0` and their new dependencies (`onnxruntime 1.32.0`, `tokenizers 0.23.3`, `huggingface_hub 1.33.0`, `hf-xet 1.8.2`, `filelock 4.6.0`, `fsspec 2026.9.0`, `flatbuffers 26.12.11`, `protobuf 7.37.0`, `mmh3 5.3.2`, `py_rust_stemmers 0.1.8`, `loguru 0.7.3`, `tqdm 4.70.1`, `win32_setctime 1.2.1`). No installed package was upgraded (dry run checked first). Versions verified by import; `pip check`: "No broken requirements found".
- `requirements.txt`: the 13 new dependencies pinned at the installed versions (`win32_setctime` with the Windows marker), so the file again equals `pip freeze` (143 lines); `pip install --dry-run -r requirements.txt` installs nothing.
- Embedding model download and cache: `docs/DATA_SOURCES.md` § "Embedding model for the RAG index" (≈ 0.22 GB, internet needed once, default cache `%TEMP%\fastembed_cache`; recommended `FASTEMBED_CACHE_PATH` outside the OneDrive repository). The model was **not** downloaded in this stage (the RAG index is not on this machine).

---

## 6. Remaining blockers and limitations

1. ~~PCBS data (Basmala)~~: received and verified 16 Dec; F08 completed; official PCBS citation added.
2. ~~RAG corpus + index~~: received and verified 16 Dec; model cached under `%LOCALAPPDATA%\fastembed_cache`.
3. **Baseline (16 Dec):** 453 collected, 453 passed, 0 skipped (`docs/STAGE5_VALIDATION_2026-12-16.md` §3).
4. Stage 4 committed as `d6399e0` (15–16 Dec, authorised). The F08 / B5 / Stage 5 work has its own commit.
5. UI (`a524aaf`, not integrated) will need the renamed fields: `pct_of_valid_area_with_runoff`, `group.all_results_summary` / `displayed_results_summary`, `n_candidates` / `n_displayed` (instead of `n_found`), `*_display`.
