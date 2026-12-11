# Progress review and step log

**Last updated:** 2026-12-11 · **Discussion:** Sunday 20 Dec 2026 · **Plan:** `docs/PLAN.md` · **Decisions:** `docs/MEETING_2026-12-11_DECISIONS.md` (professors), `docs/TEAM_DECISIONS_2026-12-11.md` (team)

**How to use this file:**
- After each step is **validated**, its owner updates the step log below.
- The other team member then checks it.
- Only after that do dependent steps start.

## Step log

| Step | Title | Owner | Status | Validated (date, by) | Notes |
| --- | --- | --- | --- | --- | --- |
| 0.1 | Git sync and working rules | Both | in progress | | `main` already contains Basmala's work (PR #1). Basmala updates `basmala` from `main`. |
| 0.2 | Decision documentation | Z | **done (awaiting Basmala's review)** | | Team decisions file, meeting file content, plan, methodology, decisions, future research updated on 11 Dec |
| 0.3 | Project skeleton and dependencies | Z | **done** | 2026-12-11, Zaina | `src/config.py`, `pytest.ini`, `tests/conftest.py`, `tests/test_config.py`; scipy 1.18.1 + pytest 9.2.0 added to `requirements.txt`; `pytest`: 3 passed |
| 0.4 | Exploratory labels (nb 03, nb 14) | Z, B | **done** | 2026-12-11, Zaina (nb 03), Basmala (nb 14) | Out-of-scope note added above §Z5 of nb 03; exploratory note (`best_match`, not used in results) added under the title of nb 14 |
| 1.1 | `src/grid.py` | Z | **done** | 2026-12-11, Zaina | `read_raster` (NoData → NaN, EPSG:28191 assigned), `master_profile`, `assert_on_master_grid`, `cell_of`, `cell_center`. `src/__init__.py` ignores the PostGIS `PROJ_LIB`/`GDAL_DATA` env vars (they broke EPSG lookups). `tests/test_grid.py` |
| 1.2 | FHI classification fix | Z | **done** | 2026-12-11, Zaina | `src/fhi.py` `classify_fhi` (round 2 dp, tie → lower class, NaN → 0) + `fhi_label`; `tests/test_fhi.py` (edges, float32 noise, WB shares, paper areas ±25 km²). nb 02 rewritten and re-run: exact Jenks = config breaks; new `results/fhi_breaks.json`, `maps/fhi_classes.png`. District check (Table 4) skipped on Zaina's machine (no `data/raw/boundaries`). **Handoff H1 → Basmala:** use `from src.fhi import classify_fhi` in Step 1.5. `pytest`: 22 passed |
| 1.3 | COD-AB version check | B | **done, method changed** | 2026-12-11, Basmala; switch agreed with Zaina | The 5 Dec files are no longer available, so the symmetric difference could not be computed. Checked instead: same version 1 and valid-from date, Nablus 605.0 km², the same 323 `schid` as the 5 Dec list, closest school 164 m from the boundary → `results/codab_version_check.csv`. The 11 Dec file has `valid_from` (not `valid_on`), Nablus `PSE.001.004` (old code in `adm2_srcid`) and 17 features (+ Latrun No Man's Land, `XJL`); nb 11 updated. Agreed with Zaina on 11 Dec: the 11 Dec file replaces the 5 Dec file of T9. |
| 1.4 | Primary school layer | B | **done (awaiting Zaina's check)** | | nb 13 rewritten: `data/processed/schools_primary_moe2015.gpkg` (layer `schools`): 323 rows, 323 unique codes, all on valid S and FHI cells, IDs unchanged. Fields `authority_inferred` (303 government / 15 UNRWA / 5 private), `locality_name` (91), `locality_code` (93), `x`, `y`, `row`, `col`. 2 schools share coordinates, 41 share a cell (kept, A7). Checks: `results/schools_primary_moe2015_checks.csv`. Append bug fixed (row replaced, never appended) and duplicate row removed from `school_counts_nablus.csv`. nb 13 ran twice without errors or duplicate rows on a test copy, then on the real `wb_FHI` (11 Dec): every output identical. Then run in full, twice, with the PCBS sheet (downloaded again 11 Dec): no duplicate row; committed with outputs. With the OSM layer missing, the counts note keeps the last OSM match (215 of 323), labelled as an earlier run. **OSM restored (11 Dec)** from Basmala's 5 Dec work folder (HOT export of 2 Dec): nb 11 regenerates the same 231 schools with the same IDs; `results/schools_moe_osm_match.csv` (215 of 323 MoE schools have an OSM school within 150 m) and `maps/schools_layers_compare_nablus.png` regenerated. **H2 → Zaina:** raw folders sent 11 Dec; layer path + schema in the second handoff. |
| 1.5 | Regenerate school FHI classes | B | **done (awaiting Zaina's check)** | | nb 12 and nb 13 use `classify_fhi`. Exactly 10 OSM + 10 MoE schools moved down one class (6 Very high → High, 4 High → Medium), all with FHI on a break: `results/fhi_class_changes_schools.csv`. MoE: Very high 189, High 100, Medium 33, Low 1, equal to `wb_fhi_class.tif` at all 323 cells. OSM: 154 / 47 / 26 / 4. Updated: both school FHI CSVs, `schools_by_fhi_class_nablus.csv`, `schools_by_fhi_class_compare_nablus.csv`, `DECISIONS.md` §3–4. Provisional files deleted. nb 11, 12 and 13 run in full on the restored OSM layer (11 Dec): OSM CSVs identical, `data/processed/schools_fhi_nablus.gpkg` and `maps/schools_by_fhi_nablus.png` regenerated. |
| 2.1–2.3 | Runoff module, tests, TEST rasters | Z | **done** | 2026-12-11, Zaina | `src/runoff.py`: `scs_runoff` (NaN → NaN, negative → error), `runoff_raster` (grid check), `uniform_rain`, `write_raster` (GeoTIFF tags + `.json` sidecar: time, git commit, inputs). `tests/test_runoff.py`: 23 tests incl. 6 hand checks, threshold, 0 ≤ Q < R, monotonic, NaN, grid mismatch, uniform 80 mm = **5.34 mm**, 6 dry-scenario rows. nb 03 now imports `scs_runoff`; re-run, `runoff_hand_checks.csv` / `runoff_scenarios.csv` byte-identical. **Handoff H3 → Basmala:** `data/processed/` is not in git, so run `python scripts/make_test_rasters.py` (writes `TEST_wb_R/Q_uniform50/80.tif` + `.json` in `data/processed/runoff/`; 50 mm → mean Q 0.74, 80 mm → 5.34). `pytest`: 45 passed |
| 3.1–3.4 | Rainfall on the master grid | Z | **done (revised: pinned run; T11 local-day window)** | 2026-12-11, Zaina | `src/rain.py`, nb 04, `tests/test_rain.py` (16 tests, fake API). **Review of 11 Dec:** (a) run time is read from the model `meta.json`, the same file the official Model Updates page loads; the Forecast API response itself carries no run time. (b) Downloads now use the **Single Runs API with `run=<init>`**, so all 10 batches are pinned to one run; offline rebuild rejects any series that does not start at that run time. The first (unpinned) run was checked afterwards: all 10 batches matched the 06 UTC run exactly. (c) Window (start, end] uses stamps start+1h … end (precipitation = preceding hour); tested. (d) Window starts after the download, so all 24 h are future forecast hours; each download takes the newest run (latest run < 10 min old → previous run) into a new folder; old runs only via `OFFLINE_RUN`. **Current run:** model run 2026-12-11 06:00 UTC, window 11 Dec 15:00 → 12 Dec 15:00 UTC, 121 unique model points (98 used), R 0–1.7 mm (mean 0.50). All checks pass incl. 3 spot checks (towns; redo with schools after H2) and identical offline rebuild. **T11 (11 Dec):** window = tomorrow's local day (Asia/Hebron), DST-aware (23/25 h days tested), day must be in the future and ≤ +90 h, archives and outputs never overwritten. Current run: `ecmwf_ifs_2026121106_req20261211T1540Z` → `wb_R_ecmwf_ifs_2026121106_for20261212.*`; spot checks 0.9 / 0.4 / 0.6 mm match. **H4 → Basmala** in the handoff ZIP. `pytest`: 71 passed |
| 4.1 | Runoff raster | Z | **done, re-run for T11/T12 (Nablus summary deferred)** | 2026-12-11, Zaina | `src/runoff.py` + `run_uniform`, `runoff_summary`; nb 05. Forecast Q = 0 on all 563,470 cells (R ≤ 1.7 mm, Ia ≥ 18 mm): correct, not a bug. Checks pass: 0 ≤ Q ≤ R, Q = 0 exactly where R ≤ 0.2S, NaN exactly where inputs NaN, 5 cells by hand (forecast + 80 mm). Uniform scenarios: 50 mm → mean Q 0.74, 80 mm → 5.34 (regression), 100 mm → 10.76. **Re-run 11 Dec 15:40 UTC (T11/T12):** forecast for local day **12 Dec** (run 06 UTC; 11 Dec 22:00 → 12 Dec 22:00 UTC): R 0–4.0 mm, Q = 0 everywhere, closest cell still 14.0 mm below Ia; new `runoff_summary` fields `min_Ia_mm`, `max_R_minus_Ia_mm`; Ia raster `wb_Ia_0.2S.tif`; Ia map panel; zero-runoff limitations section. Current outputs: `data/processed/runoff/wb_Q_ecmwf_ifs_2026121106_for20261212.tif` + `.json` (the earlier `..._from2026121115_24h` files are kept), `results/runoff_summary_*.csv`, `results/runoff_hand_checks_wb_Q_*.csv`, `maps/runoff_Q_*.png`. **Deferred:** Nablus-only rows (need Nablus boundary from Basmala). **H5 → Basmala:** Q raster via Drive. |
| 4.V | QGIS spatial and visual validation (before 8.1) | Z | **ready to start** (rasters); schools/boundary part waits for B | | Guide + expected values: `docs/QGIS_VALIDATION.md`. Prepared layers: `scripts/make_fhi_class_raster.py` → `data/processed/fhi/wb_fhi_class.tif` (+ `.qml` style; cells per class 43,425 / 84,800 / 158,312 / 205,640 / 69,849); `scripts/make_test_rasters.py` now also writes 100 mm (mean Q 10.76). Found while preparing: FHI and S NoData masks differ (1,610 cells S-only, 166 FHI-only, borders); expected under T5. Project saved as `tests/acceptance/qgis_reference.qgz` (reused in 10.1). |
| 5.1 | School indicators I1 + I2, screening table | B | **done on TEST and the 12 Dec forecast (awaiting Zaina's check)** | | `src/schools.py` (`window_offsets`, `sample_cells`, `neighbourhood_stats`, `i1_values` with `Ia_mm` (T12), `screening_table`), `tests/test_schools.py` (17 synthetic tests with known answers: windows 21/81, coverage A4, NoData never 0, grid edges, Q = `scs_runoff`, T2 tie). nb 15: `results/school_screening_nablus_<run>.csv` + `data/processed/..._<run>.gpkg` for TEST 50/80/100 and `ecmwf_ifs_2026121106_for20261212`; every row Q = `scs_runoff(R, S)`. I1 vs I2 on TEST-50 reproduces the review: 5 / 88 / 203 distinct values (to 0.001 mm), 175 tied, rank correlation 0.78 / 0.69, 138 / 184 differ > 50 %. Difference from the review: 63 (250 m) and 15 (500 m) schools tie at the top of I2, exactly the schools whose whole window is S = 90. 12 Dec forecast: R 0.1–2.7 mm at the schools, Q = 0 at all 323 and within 500 m; closest school 15.3 mm below its Ia. `docs/DATA_DICTIONARY.md`. **QGIS hand check done (11 Dec, QGIS 3.44):** `scripts/qgis_handcheck.py` recomputes the 5 schools of `results/school_screening_handcheck_TEST_uniform80.csv` with QGIS's raster sampling and Zonal Statistics (S, R, Ia, Q, SCS-CN, FHI, FHI class, n_valid / Q_mean / Q_max for 250 and 500 m): 60 of 60 checks agree (`results/qgis_handcheck_TEST_uniform80.csv`); circles and cells look aligned on the map. nb 15 run on the real `wb_FHI` (11 Dec): every output identical; committed with outputs. `pytest` with the rasters: 88 passed. **H6 → Zaina:** `src/schools.py` + screening table (in the PR). |
| 5.2 | School maps | B | pending | | |
| 6.1 | PCBS import + crosswalk | B | pending | | |
| 7.1–7.2 | RAG index, layer catalogue | B | pending | | |
| 8.1 | MCP server | Z | pending | | |
| 9.1–9.2 | Agent, Streamlit UI | Z, B | pending | | |
| 10.1–10.2 | Acceptance tests | Both | pending | | |
| 11.1–11.2 | Setup guide, slides, rehearsal | Both | pending | | |

**Progress (11 Dec), measured by effort:**
- **≈ 26 % overall.**
- Scientific foundations: ≈ 80 %.
- Production pipeline: ≈ 10 %.
- Course system: 0 %.
- 0 of 6 official deliverables done.

## Status of existing work (reviewed 11 Dec)

| Item | Owner | Status | Category | Action |
| --- | --- | --- | --- | --- |
| `01_check_fhi_and_s_rasters`, `raster_facts.csv`, `fhi_histogram.png` | Z | Done | Production check | Keep |
| CRS check (`crs_check_s90_nablus.png`, `raster_check.qgz`) | Z | Done | Production check | Keep. EPSG:28191 is assigned explicitly. |
| `02` FHI classes | Z | **Done (1.2)** | Production | Tie rule and rounding fixed; new outputs `fhi_breaks.json`, `fhi_classes.png` |
| `02` CN map, `s_cn_table.csv` | Z | Done | Data understanding | Keep (T1) |
| `03` runoff function, hand checks, curves | Z | **Done (2.1)** | Production logic | Now in `src/runoff.py` with tests; nb 03 imports it |
| `03` dry → average soil (AMC) | Z | Done | **Exploratory** | Label it "out of scope" (Step 0.4). Its dry rows become regression tests. |
| `11_schools` (OSM 231 / 217) | B | Done | Secondary source | Keep for comparison (T6) |
| `12_sample_fhi` | B | **Partial** | Must regenerate | Use `classify_fhi` (Step 1.5) |
| `13_moe2015_schools` (MoE 323) | B | **Partial** | Primary source | Fix three things: (a) it classifies unrounded FHI; (b) it appends to `school_counts_nablus.csv` on every run; (c) it needs the regenerated classes. Steps 1.4–1.5. |
| `14_openmeteo` | B | Done | **Exploratory** | Label it: it uses `best_match` and is not used in the results (Step 0.4) |
| `docs/sunday_meeting_brief.pdf` | Z | **Outdated** | | Untrack it in Step 0.1 |
| `README.md` | Both | **Missing** | | Becomes the setup guide (Step 11.1) |

## Handoffs and branch status (11 Dec)

- Zaina's commit `2b96525` (Steps 1.1–2.3) is on `zaina`, not yet pushed. `origin/basmala` has no commits beyond `main`, so merging is conflict-free.
- Route: push `zaina` → PR into `main` → Basmala runs `git fetch origin` and `git merge origin/main` on `basmala`.
- H1 (`src/fhi.py`) and H3 (`scripts/make_test_rasters.py`, now 50/80/100 mm) are in git. H4/H5 (forecast R and Q for 12 Dec), the FHI class raster and the Ia raster are data files: sent as `handoff_basmala_2026-12-11.zip` (README inside).
- Basmala shares her 5 Dec boundary file and MoE school layer (agreed dataset). She may compare the latest HDX version separately; it replaces nothing without a joint decision.

## Objective check (11 Dec, after re-listening to the meeting)

**Professor's objective:** help assess whether *tomorrow's* expected rainfall could create flood-related hazards for schools and students. It is not only static susceptibility, and not our own weather model.

**Supported by the current approach:** the forecast R → per-cell Q (each cell's own S) → I1/I2 at each school, with FHI side by side (T3, T10).

**Decisions of 11 Dec (after the objective review):**

| ID | Decision | Status |
| --- | --- | --- |
| D1 → **T11** | Rainfall window = tomorrow's local calendar day (Asia/Hebron, 00:00 → 00:00, DST-aware) | **Confirmed, implemented** |
| D2 → **T12** | Ia = 0.2 S reported with R and Q; I1 gets `Ia_mm` (schema note sent to Basmala) | **Confirmed, implemented** in nb 05 / summaries / QGIS guide |
| D3 | School hazard-assessment method decided by the team from the literature (no further professor meetings) | **Proposal ready:** `docs/HAZARD_METHODOLOGY_PROPOSAL.md` (T13 status, T14 sorting, T15 I3 option B, A8). T10 stands until decided. |
| D4 | Student numbers | **Rejected:** not needed, not a deliverable |

**Limitations to state with every result:**
- one deterministic forecast run (no ensemble);
- R has 9 km detail;
- 24 h totals carry no rainfall intensity, so short convective bursts can be missed;
- no routing: water from upslope, wadis or streets is not included;
- no urban drainage;
- S is fixed and given for dry conditions (P3), so wet antecedent soil would give more runoff;
- not validated against observed floods.

## Deferred validation / analysis (waiting for data)

| Item | Waiting for | Then |
| --- | --- | --- |
| Table 4 district check (nb 02) | Nablus/district boundaries (B) | re-run nb 02 |
| Nablus-only runoff summary (nb 05) | Nablus boundary (B) | add a `mask=` row with `runoff_summary` |
| Rainfall spot checks at 3 MoE schools (nb 04) | MoE school layer, H2 (B) | replace the 3 towns |
| QGIS validation §8 (schools, Nablus boundary) | H2 + boundary (B) | `docs/QGIS_VALIDATION.md` §8 |
| I3 upslope contribution | team decision T15 (proposal) | time-boxed 8 h after 8.1 part A |
| Archived heavy-rain forecast for the demo | optional, not a current priority | Single Runs API keeps runs back to 2024: only a `run=` and window override would be needed |
- District boundaries are **not** needed for Phase 3. They are needed for Nablus summaries (4.1), the MCP place tools (8.1) and the PCBS crosswalk (6.1); Basmala already has `pse_admin2.shp` (Step 1.3) and should share `data/raw/boundaries/` via Drive. The Table 4 district check in nb 02 is optional validation.

## Next steps in dependency order (updated 11 Dec, evening)

**Zaina, now (independent):**
1. Commit/push today's work (T11/T12, QGIS guide, proposal); send the handoff ZIP.
2. QGIS validation §0–7 (`docs/QGIS_VALIDATION.md`, ≈ 1.5–2 h).
3. Team decision on `docs/HAZARD_METHODOLOGY_PROPOSAL.md` (T13, T14, T15, A8).

**Then 8.1 part A (after 1–3).** MCP tools that do not need Basmala's data:
- `point_query` (FHI, class, S, Ia, R, Q at a point);
- `runoff_scenario` (forecast or uniform mm);
- `area_by_class` (drawn polygon or buffer);
- `resolve_study_area` (point, buffer or drawn polygon);
- the server skeleton, error handling (outside coverage, NoData, service down → archived run).

**Basmala, in parallel:**
1.3 → 1.4 (H2: share the 5 Dec boundary + MoE layer now) → 1.5 → 5.1 on TEST then the 12 Dec forecast, **adding `Ia_mm` to I1** (T12) → 5.2; 6.1 (H7); 7.1 + 7.2 (H8); 9.2 against a mock agent.

**Blocked by missing data (waiting for H2 / boundary):**
- QGIS §8;
- nb 02 Table 4;
- nb 05 Nablus row;
- nb 04 school spot checks;
- `resolve_study_area` by place name;
- `schools_near`, `schools_in_area`, `school_profile`, `aggregate` (also need H6).

**Need H7 / H8:** `pcbs_indicator` (H7); `list_layers`, `describe_layer`, `search_documents` (H8).

**Depend on the D3 decision (T13/T14):**
- the school status field and sorting in `schools_in_area`, `school_profile`, `aggregate`;
- the answer templates in 9.1;
- the UI legend (9.2);
- acceptance queries about schools (10.1).

**Depend on the I3 decision (T15):**
- the I3 columns in the screening table (Basmala 5.1, + ≈ 1 h);
- the I3 fields in the school tools;
- an I3 QGIS check (GRASS `r.watershed flow=`).

**Afterwards:**
- I3 (if adopted, ≤ 8 h);
- 8.1 part B;
- 9.1 agent;
- 10.1 → 10.2 → 11.1 → 11.2.

## Inconsistencies to fix (with the step that fixes each)

1. ~~**FHI tie rule.** Notebook 02 (fixed in 1.2); notebooks 12 and 13 put a value equal to a break in the **upper** class; T2 requires the lower class.~~ **Fixed in 1.5** (11 Dec): nb 12/13 use `classify_fhi`.
2. ~~**FHI rounding.** Notebook 12 rounds FHI before classifying; notebook 13 does not.~~ **Fixed in 1.5** (`classify_fhi` rounds).
3. ~~**Duplicate row** in `school_counts_nablus.csv`: notebook 13 appends a row every time it runs.~~ **Fixed in 1.4.**
4. ~~**Provisional labels.** `fhi_breaks_provisional.json` and `fhi_classes_provisional.png` still say "provisional".~~ **Fixed:** new files in 1.2; the two provisional files deleted in 1.5.
5. ~~**Outdated text in `DECISIONS.md`.** §3–4 still give the old class counts and the phrase "provisional breaks".~~ **Fixed in 1.5.**
6. ~~**No production tools.** `requirements.txt` lacks `scipy` and `pytest`, and `src/` and `tests/` don't exist yet.~~ **Fixed in 0.3** (11 Dec).
7. ~~**Unlabelled exploratory notebook.** `14_openmeteo` uses `best_match` without saying it is exploratory.~~ **Fixed in 0.4.**
8. ~~**COD-AB codes.** Our files use `PS0115`; the current HDX version uses `PSE.001.004` (the old code is kept in `srcid`).~~ **Fixed in 1.3:** the 11 Dec file is used; old code in `adm2_srcid`; `DATA_SOURCES.md` updated. `docs/QGIS_VALIDATION.md` §8 still says `srcid` = `PS0115` (Zaina's file): the field is `adm2_srcid`.
9. ~~**Open-Meteo entry in `DATA_SOURCES.md`.**~~ Fixed in 3.x: `best_match` row labelled exploratory; production `ecmwf_ifs` row added.
10. ~~**No run metadata.**~~ Fixed: `write_raster` tags (2.1) and rainfall `manifest.json` per run (3.x).

## Outputs to regenerate after the FHI correction (Steps 1.2 and 1.5)

| File | Owner | Expected change |
| --- | --- | --- |
| `results/fhi_breaks_provisional.json` → `results/fhi_breaks.json` | Z | Same breaks, new rule. West Bank shares 7.73 / 15.09 / 28.17 / 36.59 / 12.43 % |
| `maps/fhi_classes_provisional.png` → `maps/fhi_classes.png` | Z | Cells whose rounded FHI equals a break (≈ 143 km²) move to the lower class |
| `results/schools_fhi_nablus.csv`, `data/processed/schools_fhi_nablus.gpkg` | B | 10 of 231 OSM schools: 6 Very high → High, 4 High → Medium |
| `results/schools_fhi_nablus_moe2015.csv`, `data/processed/schools_nablus_moe2015_clean.gpkg` | B | 10 of 323 MoE schools: 6 Very high → High, 4 High → Medium |
| `results/schools_by_fhi_class_nablus.csv`, `results/schools_by_fhi_class_compare_nablus.csv` | B | Expected MoE counts: Very high 189, High 100, Medium 33 (verify) |
| `maps/schools_by_fhi_nablus.png`, `maps/schools_layers_compare_nablus.png` | B | Colours of those 20 schools |
| `results/school_counts_nablus.csv` | B | Duplicate row removed |

**Not affected:**
- `raster_facts.csv`, `s_cn_table.csv`, `cn_from_s.png`
- all runoff outputs
- the school cleaning logs
- the Open-Meteo sample

## Key evidence (details in `docs/DECISION_REVIEW_2026-12-11.md`)

**Why S must never be averaged.** Mean Q for a uniform 80 mm storm:

| Method | Mean Q |
| --- | --- |
| Each cell's own S | **5.34 mm** |
| One average S (298 mm) | 1.31 mm |
| CN = 50 everywhere | 3.01 mm |

**FHI breaks.** Jenks on all 562,026 cells gives 3.77 / 4.63 / 5.13 / 5.65, and these reproduce Shadeed (2019) Table 4 within 0.9 percentage points on average.

**NoData.** Nablus has 0 missing cells; the nearest one is 5.3 km from any school.
