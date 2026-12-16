# Progress review and step log

**Last updated:** 2026-12-15 · **Discussion:** Sunday 20 Dec 2026 · **Plan:** `docs/PLAN.md` · **Decisions:** `docs/MEETING_2026-12-11_DECISIONS.md` (professors), `docs/TEAM_DECISIONS_2026-12-11.md` (team)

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
| 1.2 | FHI classification fix | Z | **done** | 2026-12-11, Zaina | `src/fhi.py` `classify_fhi` (round 2 dp, tie → lower class, NaN → 0) + `fhi_label`; `tests/test_fhi.py` (edges, float32 noise, WB shares, paper areas ±25 km²). nb 02 rewritten and re-run: exact Jenks = config breaks; new `results/fhi_breaks.json`, `maps/fhi_classes.png`. District check (Table 4) **done 12 Dec** with Basmala's boundaries: mean difference 0.91 percentage points (Nablus within 0.9; largest 3.35 pp, Jerusalem Low), `results/fhi_class_check_table4.csv`. **Handoff H1 → Basmala:** use `from src.fhi import classify_fhi` in Step 1.5. (Supersedes the 11 Dec note "District check skipped on Zaina's machine (no `data/raw/boundaries`)".) `pytest`: 22 passed |
| 1.3 | COD-AB version check | B | **done, method changed; closed (T9 amended)** | 2026-12-11, Basmala (switch agreed with Zaina); 2026-12-12, Zaina (checked) | The 5 Dec files are no longer available, so the symmetric difference could not be computed. Checked instead (Basmala): same version 1 and valid-from date, Nablus 605.0 km², the same 323 `schid` as the 5 Dec list, closest school 164 m from the boundary → `results/codab_version_check.csv`. The 11 Dec file has `valid_from` (not `valid_on`), Nablus `PSE.001.004` (old code in `adm2_srcid`) and 17 features (+ Latrun No Man's Land, `XJL`); nb 11 updated. Agreed with Zaina on 11 Dec: the 11 Dec file replaces the 5 Dec file of T9. **Zaina's check (12 Dec):** all 17 geometries valid, Nablus = 605.0 km² in EPSG:28191, reproduces Table 4 (mean difference 0.91 pp, `results/fhi_class_check_table4.csv`). Accepted as the boundary of record (T9 amended). |
| 1.4 | Primary school layer | B | **done, checked by Zaina** | 2026-12-11, Basmala; 2026-12-12, Zaina | nb 13 rewritten: `data/processed/schools_primary_moe2015.gpkg` (layer `schools`): 323 rows, 323 unique codes, all on valid S and FHI cells, IDs unchanged. Fields `authority_inferred` (303 government / 15 UNRWA / 5 private), `locality_name` (91), `locality_code` (93), `x`, `y`, `row`, `col`. 2 schools share coordinates, 41 share a cell (kept, A7). Checks: `results/schools_primary_moe2015_checks.csv`. Append bug fixed (row replaced, never appended) and duplicate row removed from `school_counts_nablus.csv`. nb 13 ran twice without errors or duplicate rows on a test copy, then on the real `wb_FHI` (11 Dec): every output identical. Then run in full, twice, with the PCBS sheet (downloaded again 11 Dec): no duplicate row; committed with outputs. With the OSM layer missing, the counts note keeps the last OSM match (215 of 323), labelled as an earlier run. **OSM restored (11 Dec)** from Basmala's 5 Dec work folder (HOT export of 2 Dec): nb 11 regenerates the same 231 schools with the same IDs; `results/schools_moe_osm_match.csv` (215 of 323 MoE schools have an OSM school within 150 m) and `maps/schools_layers_compare_nablus.png` regenerated. **H2 → Zaina:** raw folders sent 11 Dec; layer path + schema in the second handoff. **Zaina's check (12 Dec, received in H2):** 323 points, 323 unique `school_id` / `source_id` = the 323 `schid` inside Nablus, all inside the polygon, `row`/`col` = `cell_of` for all 323. `name_ar` holds English for 229 schools (source issue, U6: name search must use both name fields). |
| 1.5 | Regenerate school FHI classes | B | **done, checked by Zaina** | 2026-12-11, Basmala; 2026-12-12, Zaina | nb 12 and nb 13 use `classify_fhi`. Exactly 10 OSM + 10 MoE schools moved down one class (6 Very high → High, 4 High → Medium), all with FHI on a break: `results/fhi_class_changes_schools.csv`. MoE: Very high 189, High 100, Medium 33, Low 1, equal to `wb_fhi_class.tif` at all 323 cells. OSM: 154 / 47 / 26 / 4. Updated: both school FHI CSVs, `schools_by_fhi_class_nablus.csv`, `schools_by_fhi_class_compare_nablus.csv`, `DECISIONS.md` §3–4. Provisional files deleted. nb 11, 12 and 13 run in full on the restored OSM layer (11 Dec): OSM CSVs identical, `data/processed/schools_fhi_nablus.gpkg` and `maps/schools_by_fhi_nablus.png` regenerated. **Zaina's check (12 Dec):** MoE classes recomputed independently from `wb_fhi_class.tif`: identical at all 323 school cells. |
| 2.1–2.3 | Runoff module, tests, TEST rasters | Z | **done** | 2026-12-11, Zaina | `src/runoff.py`: `scs_runoff` (NaN → NaN, negative → error), `runoff_raster` (grid check), `uniform_rain`, `write_raster` (GeoTIFF tags + `.json` sidecar: time, git commit, inputs). `tests/test_runoff.py`: 23 tests incl. 6 hand checks, threshold, 0 ≤ Q < R, monotonic, NaN, grid mismatch, uniform 80 mm = **5.34 mm**, 6 dry-scenario rows. nb 03 now imports `scs_runoff`; re-run, `runoff_hand_checks.csv` / `runoff_scenarios.csv` byte-identical. **Handoff H3 → Basmala:** `data/processed/` is not in git, so run `python scripts/make_test_rasters.py` (writes `TEST_wb_R/Q_uniform50/80.tif` + `.json` in `data/processed/runoff/`; 50 mm → mean Q 0.74, 80 mm → 5.34). `pytest`: 45 passed |
| 3.1–3.4 | Rainfall on the master grid | Z | **done (revised: pinned run; T11 local-day window)** | 2026-12-11, Zaina | `src/rain.py`, nb 04, `tests/test_rain.py` (16 tests, fake API). **Review of 11 Dec:** (a) run time is read from the model `meta.json`, the same file the official Model Updates page loads; the Forecast API response itself carries no run time. (b) Downloads now use the **Single Runs API with `run=<init>`**, so all 10 batches are pinned to one run; offline rebuild rejects any series that does not start at that run time. The first (unpinned) run was checked afterwards: all 10 batches matched the 06 UTC run exactly. (c) Window (start, end] uses stamps start+1h … end (precipitation = preceding hour); tested. (d) Window starts after the download, so all 24 h are future forecast hours; each download takes the newest run (latest run < 10 min old → previous run) into a new folder; old runs only via `OFFLINE_RUN`. **Current run:** model run 2026-12-11 06:00 UTC, window 11 Dec 15:00 → 12 Dec 15:00 UTC, 121 unique model points (98 used), R 0–1.7 mm (mean 0.50). All checks pass incl. 3 spot checks (towns; redo with schools after H2) and identical offline rebuild. **T11 (11 Dec):** window = tomorrow's local day (Asia/Hebron), DST-aware (23/25 h days tested), day must be in the future and ≤ +90 h, archives and outputs never overwritten. Current run: `ecmwf_ifs_2026121106_req20261211T1540Z` → `wb_R_ecmwf_ifs_2026121106_for20261212.*`; spot checks 0.9 / 0.4 / 0.6 mm match. **H4 → Basmala** in the handoff ZIP. `pytest`: 71 passed. **12 Dec:** spot checks now at 3 MoE schools (NBL-1145 near Nablus centre, NBL-1024 Huwwara, NBL-1257 northernmost): archived 12 Dec run 0.9 / 0.4 / 0.2 mm = direct API, same model points; new run 12 Dec 06 UTC for local day **13 Dec** (R 0–0.1 mm, all checks pass, offline rebuild identical); `forecast_freshness` labels a run current only if its day is tomorrow, otherwise ARCHIVED (maps, summaries). `pytest`: 93 passed |
| 4.1 | Runoff raster | Z | **done, re-run for T11/T12; Nablus summary done 12 Dec** | 2026-12-11, Zaina | `src/runoff.py` + `run_uniform`, `runoff_summary`; nb 05. Forecast Q = 0 on all 563,470 cells (R ≤ 1.7 mm, Ia ≥ 18 mm): correct, not a bug. Checks pass: 0 ≤ Q ≤ R, Q = 0 exactly where R ≤ 0.2S, NaN exactly where inputs NaN, 5 cells by hand (forecast + 80 mm). Uniform scenarios: 50 mm → mean Q 0.74, 80 mm → 5.34 (regression), 100 mm → 10.76. **Re-run 11 Dec 15:40 UTC (T11/T12):** forecast for local day **12 Dec** (run 06 UTC; 11 Dec 22:00 → 12 Dec 22:00 UTC): R 0–4.0 mm, Q = 0 everywhere, closest cell still 14.0 mm below Ia; new `runoff_summary` fields `min_Ia_mm`, `max_R_minus_Ia_mm`; Ia raster `wb_Ia_0.2S.tif`; Ia map panel; zero-runoff limitations section. Current outputs: `data/processed/runoff/wb_Q_ecmwf_ifs_2026121106_for20261212.tif` + `.json` (the earlier `..._from2026121115_24h` files are kept), `results/runoff_summary_*.csv`, `results/runoff_hand_checks_wb_Q_*.csv`, `maps/runoff_Q_*.png`. (The 11 Dec note "Deferred: Nablus-only rows (need Nablus boundary from Basmala)" is resolved:) **12 Dec:** Nablus Governorate rows added (60,507 cells, 0 NoData): archived 12 Dec R mean 1.17 mm, Q = 0, R − Ia ≤ −15.3 mm; 13 Dec Q = 0 (R − Ia ≤ −18.0); uniform 50/80/100 mm mean Q 0.85 / 6.57 / 13.10 mm (Nablus) vs 0.74 / 5.34 / 10.76 (West Bank). **H5 → Basmala:** Q raster via Drive. |
| 4.V | QGIS spatial and visual validation (before 8.1) | Z | **done** (all ★ sections 0–9 pass; earlier status "ready, all layers available", 12 Dec) | 2026-12-13, Zaina (QGIS 4.2.3); review 2026-12-13 | Guide + expected values: `docs/QGIS_VALIDATION.md`. Prepared layers: `scripts/make_fhi_class_raster.py` → `data/processed/fhi/wb_fhi_class.tif` (+ `.qml` style; cells per class 43,425 / 84,800 / 158,312 / 205,640 / 69,849); `scripts/make_test_rasters.py` now also writes 100 mm (mean Q 10.76). Found while preparing: FHI and S NoData masks differ (1,610 cells S-only, 166 FHI-only, borders); expected under T5. Project saved as `tests/acceptance/qgis_reference.qgz` (reused in 10.1). Independent of Basmala's 5-school QGIS hand check of the screening table (Step 5.1). **Results (13 Dec):** grids aligned (same cell in S, FHI class, R); FHI class difference 0/0 on 562,026 cells; Ia difference ≤ 0.000003 mm (float32); R patches follow the Voronoi edges, schools 0.9 / 0.4 / 0.2 mm; R − Ia max −14.0; Q80 difference 0 on 563,470 cells, mean 5.343; Nablus 604.999 km², 60,507 cells, Q80 mean 6.566, R 0.1 / 2.7 / 1.174; 323 schools, classes 189 / 100 / 33 / 1 / 0, all sampled values = Python; I2 21 / 81 by exact distance. The polygon buffer first gave 73 at 500 m because 12 cell centres lie exactly on the circle; the guide now counts by distance. Evidence: 7 screenshots in `docs/figures/qgis_validation/`. |
| D3 | Final scope decisions (T13 status, T14 sorting, T15 I3 = option A) | Both | **decided 12 Dec** | 2026-12-12, Zaina | `src/screening.py` `runoff_status` + `tests/test_screening.py` (16 cases incl. runoff at school and nearby, NoData, insufficient coverage). Docs: team decisions, methodology, proposal marked decided. |
| 5.1 | School indicators I1 + I2, screening table | B | **done on TEST and the 12 Dec forecast; H6 received, cross-checked by Zaina** | 2026-12-11, Basmala; 2026-12-12, Zaina | `src/schools.py` (`window_offsets`, `sample_cells`, `neighbourhood_stats`, `i1_values` with `Ia_mm` (T12), `screening_table`), `tests/test_schools.py` (17 synthetic tests with known answers: windows 21/81, coverage A4, NoData never 0, grid edges, Q = `scs_runoff`, T2 tie). nb 15: `results/school_screening_nablus_<run>.csv` + `data/processed/..._<run>.gpkg` for TEST 50/80/100 and `ecmwf_ifs_2026121106_for20261212`; every row Q = `scs_runoff(R, S)`. I1 vs I2 on TEST-50 reproduces the review: 5 / 88 / 203 distinct values (to 0.001 mm), 175 tied, rank correlation 0.78 / 0.69, 138 / 184 differ > 50 %. Difference from the review: 63 (250 m) and 15 (500 m) schools tie at the top of I2, exactly the schools whose whole window is S = 90. 12 Dec forecast: R 0.1–2.7 mm at the schools, Q = 0 at all 323 and within 500 m; closest school 15.3 mm below its Ia. `docs/DATA_DICTIONARY.md`. **QGIS hand check done (11 Dec, QGIS 3.44):** `scripts/qgis_handcheck.py` recomputes the 5 schools of `results/school_screening_handcheck_TEST_uniform80.csv` with QGIS's raster sampling and Zonal Statistics (S, R, Ia, Q, SCS-CN, FHI, FHI class, n_valid / Q_mean / Q_max for 250 and 500 m): 60 of 60 checks agree (`results/qgis_handcheck_TEST_uniform80.csv`); circles and cells look aligned on the map. nb 15 run on the real `wb_FHI` (11 Dec): every output identical; committed with outputs. `pytest` with the rasters: 88 passed. **H6 → Zaina:** `src/schools.py` + screening table (merged into `main` in PR #6, 12 Dec). **Zaina's cross-check (12 Dec):** at the 4 reference schools of `docs/QGIS_VALIDATION.md` §8 (NBL-1145, 1024, 1257, 1001) FHI, class, S, Ia, Q(80 mm) and `n_valid_250/500` = 21/81 equal the expected values; 12 Dec forecast R = 0.9 / 0.4 / 0.2 / 0.4 mm = nb 04 spot checks; classes 189 / 100 / 33 / 1. `src.screening.runoff_status` runs on her columns as they are (`Q_mm`, `pct_runoff_500`, `status_500`): 12 Dec forecast → 323 `no_modelled_runoff`; TEST 50 mm → 277 `runoff_at_school`, 44 `runoff_nearby`, 2 `no_modelled_runoff` (= her summary: 277 at the cell, 321 within 500 m); 80 and 100 mm → 323 `runoff_at_school`. **Final schema done (Basmala, 14 Dec):** `runoff_status` (via `src.screening.runoff_status`, T13) as the last column, `window_local_date` next to `run` (empty for TEST scenarios), `status_250` / `status_500` renamed `coverage_250` / `coverage_500`; no I3 columns (T15). Order frozen in `src.schools.SCREENING_COLUMNS` (31 columns, tested). New `screening_for_run(r_path, q_path)` + `write_screening` build and write the table for any R/Q pair on the master grid (run name from the Q file, local day from its `.json`), so a new forecast needs no code change. nb 15 re-run: all values of the 11 Dec tables unchanged; `runoff_status` counts = Zaina's cross-check (50 mm 277/44/2/0; 80, 100 mm 323 at school; 12 Dec forecast 323 `no_modelled_runoff`). `tests/test_schools.py`: 26 tests (9 new). |
| 5.2 | School maps | B | **done** | 2026-12-14, Basmala | nb 15 section 5.2: `maps/final_schools_fhi_class.png` (static, 189 / 100 / 33 / 1), `maps/final_schools_I1_Q_TEST_uniform50.png`, `maps/final_schools_I2_Qmean500_TEST_uniform50.png` (50 mm scenario, labelled "not a forecast": the 12 Dec forecast has Q = 0 at every school). Title, legend, units, source, run and CRS on each. |
| 6.1 | PCBS import + crosswalk | B | **done (H7)** | 2026-12-14, Basmala | `scripts/download_pcbs_hub.py` (3 PCBS hub layers + manifest), `scripts/import_pcbs.py`, `src/pcbs.py` (`indicator`, `list_indicators`, `resolve_geography`, `school_locality`), `tests/test_pcbs.py` (23 tests). `data/processed/pcbs/`: `pcbs_indicators.csv` (8 indicators: schools by authority 2011/12–2024/25 by country / region / governorate; locality census 2017; locality estimates 2017–2026), `crosswalk_geography.csv` (16 governorates by code to COD-AB, 613 localities), `localities_pcbs.gpkg` + gazetteer, `school_locality_nablus.csv` (all 323 schools inside a PCBS locality polygon; 92 agree with the MoE code, 1 flagged for review), `moe_localities_westbank.csv` (422 / 422 MoE locality codes match). Checks: `results/pcbs_value_checks.csv` (6 agree, incl. 67 localities summing to the PCBS Nablus total 388,321). Not added: basic-stage enrolment (PCBS site not reachable from the build machine; can be added in the same long format). Licence of the hub layers: none stated (see DATA_SOURCES). **Zaina's check (15 Dec):** code reviewed during the integration of PR #9; the data files (PCBS inputs and outputs) are not in Git and have not been received yet, so the counts above are not yet verified. **Verified 15 Dec (B5):** archive checksums match; `import_pcbs.py` reproduces the outputs (CSV identical; polygons equal up to floating-point noise); 613 valid polygons, unique codes, 422 / 422 MoE codes; `openpyxl` was missing from `requirements.txt` (now pinned); NBL-1071 still flagged for review; the locality value checks now cite the official PCBS layer (`docs/STAGE5_VALIDATION_2026-12-16.md` §1.3). **NBL-1071 (AUD2-F07) decided 16 Dec, Basmala:** al-Tawil (PCBS boundary) for statistics and grouping by locality, Aqraba as the Ministry label (`docs/DECISIONS.md` §4 item 7); no data change. |
| 7.1–7.2 | RAG index, layer catalogue | B | **done (H8)** | 2026-12-14, Basmala | `rag/corpus/manifest.json` (7 documents incl. 2 on school safety in floods: FEMA P-424 Ch. 5 and the GADRRRES CSSF 2022–2030), `scripts/download_rag_corpus.py`, `scripts/build_rag_index.py`, `src/rag.py` (`search_documents`: page or section citation, "no matching passage" below a calibrated score), `tests/test_rag.py` (10 / 10 test questions, 6 Arabic, right document and page in top 3; off-topic → no passage). `catalogue/layers.yaml` (14 layers) + `src/catalogue.py` (`list_layers`, `describe_layer`) + `tests/test_catalogue.py`. PDFs and index not in Git (copy `rag/` via Drive). Missing from the corpus: Shadeed & Almasri 2010, NEH 630 Ch. 10 (not downloadable from the build machine). **Zaina's check (15 Dec):** code reviewed during the integration of PR #9; the PDFs and the index have not been received yet, so the retrieval results are not yet re-run. **Verified 15 Dec (B5):** 188 chunks, page citations inside the PDF ranges, embeddings compatible with the installed model (cosine ≥ 0.999999), 10 / 10 benchmark questions in the top 3, 4 / 4 off-topic → no match. A separate rebuild reproduces the PDF chunks. The shipped index is slightly stale for the project documents (`DATA_SOURCES` grew); the original was kept (§1.4 of `docs/STAGE5_VALIDATION_2026-12-16.md`). **16 Dec, Basmala (audit AUD2-F08 / F09):** `index_meta.json` records the SHA-256 of every corpus file; `search_documents` reports `index_built_utc` and whether the corpus changed since (MCP `technical.index`, warning `documents_index_outdated`); reference lists left out of the index (manifest `skip`); index rebuilt (181 passages); thresholds unchanged, benchmark 10 / 10, off-topic 4 / 4; short definition questions documented as a limitation (`docs/DATA_DICTIONARY.md`). New index handed over with SHA-256 (`rag_index_2026-12-16.zip`). |
| 8.1 | MCP server — Part A (6 tools: `search_places`, `resolve_study_area`, `point_query`, `runoff_scenario`, `area_by_class`, `schools_near`) | Z | **Part A implemented (14 Dec); reviewed 14–15 Dec; corrections implemented 15 Dec on `integration-2026-12-15` (Stage 4: F01–F07, F09, F10; F08 data part deferred until the PCBS files are received; see `docs/MCP_PART_A_FIXES.md`), committed `d6399e0`; F08 completed and Stage 5 regression done 15 Dec (`docs/STAGE5_VALIDATION_2026-12-16.md`: 453 / 453 tests, real stdio server via MCP Inspector CLI); **Part B implemented 15 Dec** (7 tools: `school_profile`, `schools_in_area`, `aggregate`, `list_layers`, `describe_layer`, `pcbs_indicator`, `search_documents`; 13 tools in total; 512 tests passed; real client + Inspector CLI; `docs/MCP_PART_B.md`); Zaina's review of Part B pending** | 2026-12-14, implemented and tested by Claude under Zaina's authorisation (303 tests passed; all 6 tools called through a real MCP client and MCP Inspector 2.19.0 CLI); Zaina's review pending | Log: `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`; review: `docs/MCP_PART_A_REVIEW.md`; contract: `docs/MCP_TOOLS.md`. Reproduces QGIS §2/§5.1/§6/§7 and the two Step 5.1 screening tables (323 schools). |
| 8.2 | Automatic forecast refresh | Z | **implemented and tested (15 Dec)**; hardened by the pre-agent stabilization (15 Dec: transactional publication with completion manifest + recovery, mandatory provenance, pointer contract, refresh status); scheduling **proposed, not installed** (`scripts/scheduling/install_refresh_task.ps1`, owner's approval needed) | 2026-12-15, implemented by Claude under Zaina's overnight authorisation; real refreshes published the forecast for **16 Dec** (run 14 Dec 12 UTC at 01:25 local; run 15 Dec 00 UTC at 13:45 local, `bundle_schema 2`) | `src/refresh.py`, `src/forecast_bundle.py`, `scripts/refresh_forecast.py`, `tests/test_refresh.py` (16), `tests/test_pre_agent_stabilization.py` (84); `docs/FORECAST_REFRESH.md`, `docs/PRE_AGENT_STABILIZATION.md` |
| — | Pre-agent backend stabilization (audit AUD2-F01–F13) | Z | **done 15 Dec, committed as `11d887a`** (Checkpoint 1); 600 / 600 tests in the provisioned environment | 2026-12-15 | `docs/PRE_AGENT_STABILIZATION.md` (findings, tests, H9 contract proposal) |
| — | Independent-audit follow-up (AUD2-F01 tests, AUD3-F01–F04, archived-run warning, AUD2-F11 setup guide) | Z | **done 15 Dec** (Checkpoint 2); 656 / 656 tests in the provisioned environment; damaged published bundles repaired or quarantined | 2026-12-15 | `docs/PRE_AGENT_STABILIZATION.md` §8, `docs/SETUP_GUIDE.md`, `tests/test_audit_followup.py` |
| 9.1 | Agent loop | Z | pending | | |
| 9.2 | Streamlit chat-and-map UI | B | **done; on the MCP tools; H9 final (16 Dec)** | 2026-12-14, Basmala; 2026-12-16, Basmala | `app/streamlit_app.py` + `app/components.py`: RTL Arabic layout, chat, folium map with Draw (click a point, draw a polygon or rectangle, click a school, or type a place), selection sent with the next question, returned layers drawn and zoomed to, FHI overlay, 323 schools coloured by FHI class, Nablus boundary, table with CSV download, tool steps, Technical Details toggle, credits (incl. GeoNames). **16 Dec, after Zaina's integration (`3075121` merged into `basmala`):** (1) **H9 final** — Zaina's §5 accepted: `app/contract.py` checks ≤ 4 options, ≤ 323 rows, `technical.forecast` / `scenario`, the scenario label, the mandatory sentences and parallel `limitation_keys`; `docs/INTERFACE_CONTRACT.md` rewritten as the final contract. (2) **AUD2-F10 fixed** — the interface reads no forecast or screening file: the base map is static (FHI class of each school's cell from the FHI raster), the rain line above the map and under each answer comes from the answer (forecast day, model run, published time, freshness, provider status, or "سيناريو افتراضي — ليس توقعاً"), freshness warnings shown as notes; no `lru_cache` of forecast data. (3) **Test assistant on the MCP tools** — `app/mock_agent.py` calls the 13 read-only tools in-process (`search_places`, `point_query`, `schools_near`, `school_profile`, `schools_in_area`, `aggregate`, `area_by_class`, `runoff_scenario`, `pcbs_indicator`, `search_documents`, ...), maps every error code as §5 (incl. `no_forecast` with the static part and scenario / archived options, `needs_radius` and `ambiguous_place` as one question, `incompatible_geography` with the published levels), renders the renamed and Part B fields (two-part school card side by side, all / displayed summaries, sorting message, groups, PCBS source link, document `cite`), never picks a radius or rain, and keeps a scenario only for follow-ups. `tests/test_app.py`: 20 tests (incl. a check that `app/` never names results, screening or forecast files, and the app run headless). Full suite in this environment: 644 passed; the 6 failures are Zaina's tests that need her 13 and 16 Dec forecast runs and her 13 Dec GeoNames snapshot (not on this machine), unchanged by this work. Checked in a browser: point → no forecast → scenario option → two-part answer and the scenario line on the map; place name → distance question; no console errors. |
| 10.1 | Arabic test set and references | B (queries, PCBS, citations), Z (QGIS) | **Basmala's part done 16 Dec; QGIS confirmation pending (Zaina)** | 2026-12-16, Basmala | `tests/acceptance/queries_ar.csv`: 30 questions (7 direct, 1 scenario over an area, 5 follow-ups in 3 conversations, 2 ambiguous, 2 incomplete data, the 4 mandatory edge cases, 4 PCBS incl. a rate, 3 RAG, 2 integrated) with expected tools, arguments, status, answer, tolerance, must / must-not say. References from the raw files only (`scripts/acceptance_references.py` → `tests/acceptance/reference/`): spatial values provisional until QGIS (already confirmed 13 Dec: Q01, Q03 part 1, Q10, Q28), PCBS values from the hub layers and the Excel table, citation pages checked by phrase. `tests/test_acceptance_set.py` (8 tests): the set is complete and the 13 MCP tools reach every deterministic reference. Open for 10.2: Q20 (retrieval returns weak passages above the threshold), Q24 (arithmetic for the rate). `tests/acceptance/README.md`. |
| 10.2 | Run, score, fix, re-run | Both | pending (needs 9.1) | | |
| 11.1–11.2 | Setup guide, slides, rehearsal | Both | pending | | |

**Integration (15 Dec, branch `integration-2026-12-15`, not yet merged into `zaina`):** Basmala's PR #9 (H6 final schema, 5.2 maps, H7 PCBS, H8 RAG + catalogue) merged with Zaina's MCP Part A checkpoint `017e50b`. H6 checked: the regenerated screening tables have the same values as before (rename + 2 new columns only). H7 / H8 code reviewed; their data files (PCBS, RAG index) have not been received yet, so those results are not yet verified. MCP Part A review findings F01–F10: corrections implemented on 15 Dec (Stage 4, `docs/MCP_PART_A_FIXES.md`; F08 data part deferred). Tests on the integration branch after Stage 4: 444 collected, 428 passed, 0 failed, 16 skipped (10 PCBS, 6 RAG: data not received). The integrated baseline stays **provisionally validated** until the PCBS and RAG tests run with real data. The 14 Dec summary below is kept as it was (one correction: 13 planned tools, not 12).

**Progress (14 Dec, after MCP Part A), measured by planned hours:**
- **≈ 52 of ≈ 126 planned hours (≈ 41 %)**: the plan grew by 10 h on 14 Dec (8.1: 16 → 22 h; new 8.2: 4 h); Part A (≈ 13 h planned) is done.
- Course system: MCP Part A done (6 of 13 tools; "12" corrected 15 Dec: `list_layers` and `describe_layer` are two tools); Part B, 8.2, agent, UI, RAG, PCBS and acceptance tests not started.
- 0 of 6 official deliverables complete (deliverable 1, the MCP server, is half done).

**Progress (13 Dec), measured by planned hours:**
- **≈ 39 of ≈ 116 planned hours (≈ 34 %)** (after QGIS validation; was ≈ 37 on 12 Dec after merging Basmala's PR #6), plus the decision and validation work not in the original plan.
- Scientific foundations (Steps 0–4, decisions, QGIS validation): **100 %** (4.V done 13 Dec).
- Production pipeline (I1/I2 table): 5.1 done (H6, merged 12 Dec); final schema (3 columns) and 5.2 maps done 14 Dec (Basmala).
- Course system (MCP, agent, UI, RAG, PCBS, tests): 0 %.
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
| `12_sample_fhi` | B | **Done (1.5)** | Secondary source | Uses `classify_fhi` (11 Dec) |
| `13_moe2015_schools` (MoE 323) | B | **Done (1.4–1.5)** | Primary source | All three fixed on 11 Dec: (a) `classify_fhi` rounds; (b) the counts row is replaced, never appended; (c) classes regenerated. Writes `schools_primary_moe2015.gpkg`. |
| `15_school_screening` (I1 + I2) | B | **Done (5.1)** | Production | Screening table for TEST 50/80/100 and the 12 Dec forecast; final schema (14 Dec) and 5.2 maps |
| `14_openmeteo` | B | Done | **Exploratory** | Label it: it uses `best_match` and is not used in the results (Step 0.4) |
| `docs/sunday_meeting_brief.pdf` | Z | **Outdated** | | Untrack it in Step 0.1 |
| `README.md` | Both | **Missing** | | Becomes the setup guide (Step 11.1) |

## Handoffs and branch status (12 Dec)

- **H2 received (11 Dec evening):** `handoff_zaina_2026-12-11.zip` (boundaries + MoE `schools_WB`) and `handoff_zaina_2026-12-11_part2.zip` (primary layer; the `(1)` copy is byte-identical). Installed in `data/raw/boundaries/`, `data/raw/schools_moe2015/`, `data/processed/schools_primary_moe2015.gpkg`; the ZIPs and READMEs moved to `data/external/handoffs_received/` (ignored by git).
- Zaina's `6d7180a` (H2 integration, T13–T15) is pushed; PR into `main` opened 12 Dec. Basmala's PR #6 (1.3–1.5, OSM restored, 5.1 + H6, QGIS hand check) was merged into `main` first; `origin/main` was merged into `zaina` locally on 12 Dec (4 documentation conflicts, combined). Backup branches: `backup/zaina-before-merge-2026-12-12`, `backup/main-at-merge-2026-12-12`. The merge was committed (`d5d37a7`) and **PR #7 merged into `main`** (`92dd024`); `zaina` and `main` then had identical files. On 13 Dec `origin/basmala` had no work beyond what is already in `main`.
- **H6 received** (in `main`): `src/schools.py`, `tests/test_schools.py`, nb 15, `results/school_screening_*.csv`, `docs/DATA_DICTIONARY.md`; cross-checked by Zaina (step 5.1).
- `handoff_basmala_2026-12-11.zip` is still sufficient: its 12 Dec forecast is now an **archived example**; Basmala's code must take the run as a parameter and record `run_id` / `window_local_date`. The 13 Dec run (R ≤ 0.1 mm, Q = 0) adds nothing she needs.

**Earlier (11 Dec):**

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
| D3 | School hazard-assessment method decided by the team from the literature (no further professor meetings) | **Decided 12 Dec:** T13 two-part assessment + `runoff_status`, T14 sorting with stated criterion, T15 I3 = option A (future work). T10 stands. |
| D4 | Student numbers | **Rejected:** not needed, not a deliverable |

**Limitations to state with every result:**
- one deterministic forecast run (no ensemble);
- R has 9 km detail;
- 24 h totals carry no rainfall intensity, so short convective bursts can be missed;
- no routing (T15): water generated upslope, in wadis or streets is not included;
- no urban drainage;
- S is fixed and given for dry conditions (P3), so wet antecedent soil would give more runoff;
- not validated against observed floods.

## Previously deferred validation (resolved 12 Dec with Basmala's H2)

| Item | Result |
| --- | --- |
| Table 4 district check (nb 02) | **Done:** mean difference 0.91 pp; Nablus 0.9 pp |
| Nablus-only runoff summary (nb 05) | **Done:** Nablus rows in every `runoff_summary_*.csv` |
| Rainfall spot checks at 3 MoE schools (nb 04) | **Done:** archived 12 Dec run 0.9 / 0.4 / 0.2 mm match; 13 Dec run 0.0 match |
| QGIS §7–8 (boundary, schools) | **Done 13 Dec** (step 4.V) |
| I3 upslope contribution | **Not implemented** (T15, option A): future work |
| Archived heavy-rain forecast | **Not added** at this stage |

## Next steps in dependency order (updated 12 Dec)

**Ready for 8.1?** **Yes** (13 Dec), once the QGIS validation commit is pushed and merged into `main`. Both prerequisites are met: methodology (T13–T15 decided, 12 Dec) and QGIS validation (4.V done, 13 Dec). (On 12 Dec: "Not yet, QGIS validation left".)

**Zaina, now:**
1. ~~Commit and push the 12 Dec work; open the PR into `main`; commit the merge of `origin/main`, push, merge the PR.~~ Done (PR #7 merged).
2. ~~QGIS ★ sections 0–9; save the evidence (§9).~~ Done 13 Dec; commit the validation document, project and 7 screenshots, then PR into `main`.
3. **8.1 part A** (≈ 7 h), tools that need no H6/H7/H8:
   - server skeleton and error handling (outside coverage, NoData, forecast unavailable → archived run labelled as archived);
   - `point_query` (FHI, class, S, Ia, R, Q, run, freshness);
   - `runoff_scenario` (forecast or uniform mm; West Bank / Nablus / drawn area);
   - `area_by_class` (FHI class or Q > 0 in a drawn polygon, buffer or governorate; m², dunums, km², %);
   - `resolve_study_area` (point, buffer, drawn polygon, governorate name; ambiguous → candidates);
   - `schools_near` (school layer only: straight-line distances).

**Basmala, in parallel (her steps):**
- ~~her PR (nb 11 `valid_from` fix, nb 13, checks, FHI change log)~~ merged (PR #6);
- ~~5.1 I1 + I2 + screening table → **H6**~~ done; ~~the 3 schema columns (`runoff_status`, `window_local_date`, `coverage_250/500`); 5.2 maps~~ done 14 Dec;
- 6.1 PCBS + crosswalk → **H7**; 7.1 RAG + 7.2 catalogue → **H8**;
- ~~9.2 Streamlit UI against a mock agent~~ done 14 Dec; H9 interface contract proposed (`docs/INTERFACE_CONTRACT.md`), to confirm with Zaina.

**Blocked:**
- ~~`schools_in_area`, `school_profile`, `aggregate`, T14 sorting → need H6~~ **unblocked** (H6 in `main`); they read the final column names after Basmala's schema change;
- `pcbs_indicator` → H7; `list_layers`, `describe_layer`, `search_documents` → H8;
- 9.1 agent → needs 8.1 (part A is enough to start);
- 10.x acceptance → needs 8.1 + 9.1 + 9.2.

**Remaining order (Zaina):** ~~QGIS~~ (done) → 8.1 A → 8.1 B school tools (H6 available) → 9.1 agent (LLM choice) → (H7/H8) remaining tools → integration with 9.2 → 10.1 spatial references in QGIS → 10.2 run/score/fix → 11.1 setup guide → 11.2 slides, rehearsal, tag.

**Remaining effort (planned hours, no new scope):**

| Who | Remaining | Items |
| --- | --- | --- |
| Zaina | ≈ 38 h (was ≈ 40 h) | ~~QGIS 2~~ done, 8.1 16 (A 7, B 9), 9.1 7, integration 2, 10.x 7, 11.x 6 |
| Basmala | ≈ 43 h (estimate; was ≈ 49 h) | ~~PR 1, 5.1 ≈ 5~~ done; schema columns + 5.2 ≈ 3, 6.1 7, 7.1–7.2 10, 9.2 12, 10.x 8, 11.x 4.5 |

Days left: 13–19 Dec (7 days) at 8–10 h/day each ≈ 56–70 h each, so the plan fits with about 1.5–2 days of buffer each. The buffer is for fixing acceptance failures, not for new features.

## Inconsistencies to fix (with the step that fixes each)

1. ~~**FHI tie rule.** Notebook 02 (fixed in 1.2); notebooks 12 and 13 put a value equal to a break in the **upper** class; T2 requires the lower class.~~ **Fixed in 1.5** (11 Dec): nb 12/13 use `classify_fhi`.
2. ~~**FHI rounding.** Notebook 12 rounds FHI before classifying; notebook 13 does not.~~ **Fixed in 1.5** (`classify_fhi` rounds).
3. ~~**Duplicate row** in `school_counts_nablus.csv`: notebook 13 appends a row every time it runs.~~ **Fixed in 1.4.**
4. ~~**Provisional labels.** `fhi_breaks_provisional.json` and `fhi_classes_provisional.png` still say "provisional".~~ **Fixed:** new files in 1.2; the two provisional files deleted in 1.5.
5. ~~**Outdated text in `DECISIONS.md`.** §3–4 still give the old class counts and the phrase "provisional breaks".~~ **Fixed in 1.5.**
6. ~~**No production tools.** `requirements.txt` lacks `scipy` and `pytest`, and `src/` and `tests/` don't exist yet.~~ **Fixed in 0.3** (11 Dec).
7. ~~**Unlabelled exploratory notebook.** `14_openmeteo` uses `best_match` without saying it is exploratory.~~ **Fixed in 0.4.**
8. ~~**COD-AB codes.** Our files use `PS0115`; the current HDX version uses `PSE.001.004` (the old code is kept in `srcid`).~~ **Fixed in 1.3 (11 Dec, Basmala) and T9 amended (12 Dec):** the 11 Dec file is the boundary of record; Nablus `PSE.001.004` (`config.NABLUS_ADM2_PCODE`), old code in `adm2_srcid`; Basmala's nb 11 uses `valid_from`; `DATA_SOURCES.md` updated. The QGIS guide note (§8 said `srcid`) is also fixed: `docs/QGIS_VALIDATION.md` now selects `"adm2_pcode" = 'PSE.001.004'` and names `adm2_srcid`.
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
