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
| 0.4 | Exploratory labels (nb 03, nb 14) | Z, B | nb 03 **done**; nb 14 pending (B) | 2026-12-11, Zaina (nb 03) | Out-of-scope note added above §Z5 of nb 03 |
| 1.1 | `src/grid.py` | Z | **done** | 2026-12-11, Zaina | `read_raster` (NoData → NaN, EPSG:28191 assigned), `master_profile`, `assert_on_master_grid`, `cell_of`, `cell_center`. `src/__init__.py` ignores the PostGIS `PROJ_LIB`/`GDAL_DATA` env vars (they broke EPSG lookups). `tests/test_grid.py` |
| 1.2 | FHI classification fix | Z | **done** | 2026-12-11, Zaina | `src/fhi.py` `classify_fhi` (round 2 dp, tie → lower class, NaN → 0) + `fhi_label`; `tests/test_fhi.py` (edges, float32 noise, WB shares, paper areas ±25 km²). nb 02 rewritten and re-run: exact Jenks = config breaks; new `results/fhi_breaks.json`, `maps/fhi_classes.png`. District check (Table 4) skipped on Zaina's machine (no `data/raw/boundaries`). **Handoff H1 → Basmala:** use `from src.fhi import classify_fhi` in Step 1.5. `pytest`: 22 passed |
| 1.3 | COD-AB version check | B | pending | | |
| 1.4 | Primary school layer | B | pending | | |
| 1.5 | Regenerate school FHI classes | B | pending | | |
| 2.1–2.3 | Runoff module, tests, TEST rasters | Z | **done** | 2026-12-11, Zaina | `src/runoff.py`: `scs_runoff` (NaN → NaN, negative → error), `runoff_raster` (grid check), `uniform_rain`, `write_raster` (GeoTIFF tags + `.json` sidecar: time, git commit, inputs). `tests/test_runoff.py`: 23 tests incl. 6 hand checks, threshold, 0 ≤ Q < R, monotonic, NaN, grid mismatch, uniform 80 mm = **5.34 mm**, 6 dry-scenario rows. nb 03 now imports `scs_runoff`; re-run, `runoff_hand_checks.csv` / `runoff_scenarios.csv` byte-identical. **Handoff H3 → Basmala:** `data/processed/` is not in git, so run `python scripts/make_test_rasters.py` (writes `TEST_wb_R/Q_uniform50/80.tif` + `.json` in `data/processed/runoff/`; 50 mm → mean Q 0.74, 80 mm → 5.34). `pytest`: 45 passed |
| 3.1–3.4 | Rainfall on the master grid | Z | pending | | |
| 4.1 | Runoff raster | Z | pending | | |
| 5.1–5.2 | School indicators I1 + I2, maps | B | pending | | |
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

## Inconsistencies to fix (with the step that fixes each)

1. **FHI tie rule.** ~~Notebook 02~~ (fixed in 1.2); notebooks 12 and 13 put a value equal to a break in the **upper** class; T2 requires the lower class. → 1.2, 1.5
2. **FHI rounding.** Notebook 12 rounds FHI before classifying; notebook 13 does not. → 1.5
3. **Duplicate row** in `school_counts_nablus.csv`: notebook 13 appends a row every time it runs. → 1.4
4. **Provisional labels.** `fhi_breaks_provisional.json` and `fhi_classes_provisional.png` still say "provisional". → 1.2 **New files written in 1.2.** The two provisional files stay until Basmala's Step 1.5, because nb 12/13 still read `fhi_breaks_provisional.json`; delete them after 1.5.
5. **Outdated text in `DECISIONS.md`.** §3–4 still give the old class counts and the phrase "provisional breaks". → 1.5 (Basmala's sections)
6. ~~**No production tools.** `requirements.txt` lacks `scipy` and `pytest`, and `src/` and `tests/` don't exist yet.~~ **Fixed in 0.3** (11 Dec).
7. **Unlabelled exploratory notebook.** `14_openmeteo` uses `best_match` without saying it is exploratory. → 0.4
8. **COD-AB codes.** Our files use `PS0115`; the current HDX version uses `PSE.001.004` (the old code is kept in `srcid`). → 1.3, `DATA_SOURCES.md`
9. **Open-Meteo entry in `DATA_SOURCES.md`.** It has no model name. → 3.x
10. **No run metadata.** ~~→ 2.1~~ `write_raster` now records time, git commit and inputs (fixed in 2.1); rainfall manifest still → 3.x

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
