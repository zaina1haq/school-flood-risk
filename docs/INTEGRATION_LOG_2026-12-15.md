# Integration log — 15 Dec 2026 (PR #9 into Zaina's MCP Part A work)

**Branch:** `integration-2026-12-15`, created from `zaina` = `017e50b` (MCP Part A checkpoint).
**Merged:** `origin/main` = `bca1320` (Merge PR #9: Basmala's H6 final schema, Step 5.2 maps, H7 PCBS, Arabic-names review list, H8 RAG + catalogue).
**Not merged:** Basmala's UI commit `a524aaf` (Step 9.2 + H9 contract proposal): it is only on `origin/basmala` and will be reviewed separately.
**Unchanged until approval:** `zaina` and `backup/zaina-partA-2026-12-15` (both `017e50b`, also on GitHub).
**Who did what:** Zaina ran every Git command; Claude resolved the conflicts and made the compatibility changes below on the integration branch, under Zaina's authorisation of 15 Dec.

## 1. Merge result

| File | Result | Resolution |
| --- | --- | --- |
| `docs/DATA_SOURCES.md` | conflict | Both kept: Zaina's GeoNames and gazetteer rows stay in the data table; Basmala's "Documents for the RAG index" section follows. Basmala's PCBS Hub row (auto-merged) kept. One sentence added to the gazetteer row: the PCBS locality polygons are now available from Basmala's Step 6.1, and their use in the gazetteer waits for the data check of finding F08. |
| `docs/PROGRESS_REVIEW.md` | conflict | Step rows: Basmala's 5.1 (final schema), 5.2, 6.1 and 7.1–7.2 taken from her side; Zaina's 8.1 (Part A) and 8.2 taken from Zaina's side. 8.1 status updated: review done, corrections pending (F01–F10). A short "Zaina's check (15 Dec)" note added to 6.1 and 7.1–7.2: code reviewed, data files not received yet, results not yet verified. An integration paragraph was added above the 14 Dec progress summary; "Last updated" set to 15 Dec. |
| `src/config.py` | merged automatically | Checked: Basmala's 5 `PCBS_*` constants and Zaina's 4 constants (`RUNOFF_OUT`, `FORECAST_POINTER`, `GEONAMES_SNAPSHOT_DIR`, `GAZETTEER_PATH`) are all present; no name clash. |
| `requirements.txt` | merged automatically | Checked: union of both sides, 130 pins, no duplicates (`mcp` 2.3.0 and its dependencies; `fastembed` 0.9.1, `pypdf` 6.17.0). |
| All other files of PR #9 | merged automatically | No overlap with Zaina's files. |

## 2. Compatibility changes (not merge conflicts)

| Change | Files | Why |
| --- | --- | --- |
| `status_250` / `status_500` → `coverage_250` / `coverage_500` | `mcp_server/tools/point_query.py` (3 places in `cell_report`), `tests/test_mcp_point.py` (2), `tests/test_mcp_schools.py` (1) | H6 renamed the columns inside `src.schools.neighbourhood_stats` (not only in the table). Without this change every MCP call with rain would fail with a KeyError. The MCP output field `coverage_status` is unchanged, so `docs/MCP_TOOLS.md` needs no change. |
| Windows-only pins marked | `requirements.txt`: `pywin32==312; sys_platform == "win32"`, `pywinpty==3.1.2; sys_platform == "win32"` | These two packages exist only on Windows; with the marker, `pip install -r requirements.txt` also works on macOS / Linux. No change on Windows. |

No scientific code or method was changed (no change in `src/`, no change of FHI breaks, SCS-CN, I1/I2, `runoff_status`, forecast rules). Historical mentions of `status_500` in earlier logs (`MCP_PART_A_IMPLEMENTATION_LOG.md`, `MCP_PART_A_REVIEW.md`, the 12 Dec note of step 5.1) are kept as written, because they describe the schema of that date.

## 3. Checks

- **Screening tables of PR #9 vs the previous ones** (read-only comparison of the committed CSVs): TEST 50 / 80 / 100 mm and the 12 Dec forecast have exactly the same values; the only differences are the rename and the two new columns `window_local_date` and `runoff_status`. `runoff_status` counts: 50 mm 277 / 44 / 2 / 0; 80 and 100 mm 323 at the school; 12 Dec forecast 323 `no_modelled_runoff` (= Zaina's cross-check of 12 Dec).
- **Full test suite on the integration branch (15 Dec, Python in `.venv`):** 353 tests collected → **337 passed, 0 failed, 16 skipped**.
  - The two MCP tests that compare the tools with the regenerated screening tables ran and passed (`test_reproduces_step_5_1_screening_tables` ×2, `test_values_equal_the_step_5_1_screening_table`).
  - Skipped, because the data files are not on this machine: 10 PCBS tests ("PCBS files not built": `test_real_values` ×7, `test_real_authorities_add_up`, `test_real_crosswalk_complete`, `test_real_every_school_has_a_locality`) and 6 RAG tests ("RAG index or fastembed not available": `test_retrieval_8_of_10_in_top_3`, `test_off_topic_gives_no_passage` ×4, `test_index_files_agree`). `fastembed` and `pypdf` are also not installed in `.venv`.
  - Tests per file: catalogue 3, config 3, fhi 14, grid 6, MCP 193 (area_tools 30, areas 39, data 24, point 27, schools 10, search 58, server 5), pcbs 23, rag 15, rain 28, runoff 26, schools 26, screening 16.
- **The integrated baseline is NOT approved yet:** the 16 data-dependent PCBS / RAG tests have not run (decision of 15 Dec: no approval on skipped data tests). Needed: Basmala's PCBS and RAG files (or a verified local rebuild) and the `fastembed` / `pypdf` installation.

## 4. Open items carried forward

- Data from Basmala (B5): PCBS inputs and outputs, RAG PDFs and index, OSM / Nablus layers, with SHA-256 and dates.
- Shared forecast-bundle validator for MCP, `screening_for_run` and Step 8.2 (coordinate with Basmala).
- MCP Part A corrections F01–F10 (approved decisions: layer-specific coverage, "< 0.001 mm" display, `internal_error`).
- RAG model cache (first run downloads about 240 MB); NRCS NEH 630 Ch. 10 as a desirable corpus addition; gazetteer entry in the catalogue (Part B); official PCBS sources instead of Wikipedia in `results/pcbs_value_checks.csv`.

## 5. Stage 4 (15 Dec, same branch, working tree — not committed)

- **Environment:** `fastembed==0.9.1` and `pypdf==6.17.0` installed into `.venv` with their dependencies (no upgrade of an installed package; `pip check` clean); the 13 new dependencies pinned in `requirements.txt` (the file equals `pip freeze` again). Embedding-model download and cache: `docs/DATA_SOURCES.md` (model not downloaded: the RAG index is not on this machine).
- **Corrections F01–F07, F09, F10** (F08 data part deferred): `docs/MCP_PART_A_FIXES.md`, finding by finding. Shared forecast-bundle validator `src/forecast_bundle.py`, now also used by Basmala's `src/schools.py::screening_for_run` (signature unchanged; the four existing screening tables reproduce with 0 cell differences; explanation for Basmala in §3 of the fixes document).
- **Files changed:** `src/forecast_bundle.py` (new), `src/grid.py`, `src/rain.py`, `src/schools.py`, `mcp_server/{areas,data,gazetteer,responses,server}.py`, `mcp_server/tools/{area_tools,point_query,schools_near,search_places,study_area}.py`, `requirements.txt`; tests `tests/test_forecast_bundle.py`, `tests/test_mcp_stage4_fixes.py` (new), `tests/test_{mcp_data,rain,schools,mcp_areas,mcp_area_tools,mcp_point,mcp_schools,mcp_server}.py`; docs `docs/MCP_PART_A_FIXES.md` (new), `docs/{MCP_TOOLS,PLAN,PROGRESS_REVIEW,REQUIREMENTS_TRACEABILITY,DATA_SOURCES,MCP_PART_A_IMPLEMENTATION_LOG}.md`, this log.
- **Tests after Stage 4:** 444 collected — **428 passed, 0 failed, 16 skipped** (the same 10 PCBS + 6 RAG data tests; skipped, not passed). The baseline stays provisionally validated.
- **Open items now:** ~~PCBS and RAG data from Basmala (16 skipped tests, F08, official PCBS sources)~~ done 16 Dec (`docs/STAGE5_VALIDATION_2026-12-16.md`); UI field renames when `a524aaf` is integrated (see §6 of the fixes document); NRCS NEH 630; gazetteer in the catalogue (Part B).
