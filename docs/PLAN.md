# Plan: School Flood Exposure Screening (roadmap v2, approved)

**Approved by Zaina and Basmala on 11 Dec 2026; final scope decisions T13–T15 on 12 Dec (see the decisions file). Discussion booked: Sunday 20 December 2026.** Decisions: `docs/TEAM_DECISIONS_2026-12-11.md`. Progress: `docs/PROGRESS_REVIEW.md` (step status log).
Replaces `ROADMAP_2026-12-11.md` (v1). The scientific steps of v1 are kept; what changed: the course system (MCP, RAG, PCBS, UI, acceptance tests) is now defined by the official brief, the schedule uses 8–10 h/day each, and the meeting file keeps its current name.

Sources read in full: `Palestine_GIS_MCP_RAG_PCBS_Project_EN.pdf` (6 pages, "the brief") and `Integrated_GIS_Planning_Questions_EN (1).pdf` (2 pages, "the integrated questions").

---

## 0. Summary

- **Recommended discussion date: Sunday 20 December 2026.** Remaining essential work ≈ **116 h** (Zaina ≈ 60 h, Basmala ≈ 56 h). Capacity at 9 h/day each: Tue 15 → ≈ 31 h each (impossible); Thu 17 → ≈ 49 h each (less than the essential work, zero time for testing — not realistic); **Sun 20 → ≈ 76 h each** (all essential work + ≈ 19 h each for debugging, integration and rehearsal).
- **Phase 8 was under-estimated:** 29 h → **≈ 62 h**. The brief makes a layer catalogue, 8 tool categories, a PCBS indicator tool with a geography crosswalk, a RAG index with page citations, an Arabic chat-**and-map** interface with map selection, and a verified 20–30-query Arabic test set all mandatory.
- **Overall completion ≈ 25 %** by effort. None of the six official deliverables exists yet; the scientific foundations are ≈ 80 % done.
- **Scope confirmed (11 Dec):** the Ramallah land-use questions are examples only; our Nablus school-flood project was suggested by the professor. The brief's technical requirements apply to our domain. No blocker.

---

## 1. Course requirements — what is mandatory

### 1.1 Mandatory (from "Implementation requirements", "Acceptance testing", "Deliverables")

| ID | Requirement (brief wording, shortened) | How our project meets it (no change to approved methods) |
|---|---|---|
| M1 | **Layer catalogue**: each layer's name, source, coverage, fields, version/date, query capability. Index documents with plan/municipality and **page** per passage. | `catalogue/layers.yaml` for FHI, S, R, Q, FHI classes, MoE schools, OSM schools, COD-AB boundaries, PCBS tables; RAG chunks carry document + page. |
| M2 | **Read-only MCP server** with tools for: layer discovery, study-area selection, point queries, distance searches, polygon intersections, area calculation, aggregation, document retrieval. **Structured results with units, sources, geometries.** | 11 tools (section 3, Phase 8) wrapping our tested `src/` functions. Read-only = never edits data. |
| M3 | **Arabic chat-and-map interface**: written queries **and map selections** (place name, point, drawn boundary); returns a short answer, an **interactive map**, and a **table** when requested; **asks a focused question** when place or distance method is ambiguous. | Streamlit + Leaflet (folium, Draw plugin), RTL Arabic, LLM with tool calling acting as the MCP client. |
| M4 | **Start-set capabilities** (brief: land-use lookup, land-use areas/%, nearby schools, areas beyond a school buffer, explanation of designations). | Our equivalents: FHI/runoff lookup at a point; area and % of each FHI class (and Q > 0) in a study area (m², dunums, km²); schools within X m of a site; schools in a drawn area with I1/I2 indicators; explanation of FHI classes / SCS-CN / limitations from cited documents. |
| M5 | **PCBS indicator tool**: structured table queried by indicator, geography, period; returns value, unit, publication link, data type; boundaries matched **by code or verified crosswalk**; incompatible geographies flagged. | `pcbs_indicator` tool over a tidy PCBS table (schools by authority, basic-stage enrolment, locality population projections) + `crosswalk_geography.csv`. |
| M6 | **RAG** over a small document collection; retrieve passages; **cite document and page**. | Corpus: Shadeed 2010/2019/2023, NRCS NEH 630 Ch. 10, our Methodology/limitations, PCBS & MoE data notes. Multilingual embeddings (Arabic questions, English documents). |
| M7 | **Acceptance testing**: 20–30 **Arabic** queries (direct, **follow-up**, incomplete data); compare features/areas/distances with **QGIS reference results**; verify citations; check PCBS lookups/joins/rates; measure tool selection, spatial accuracy, citation accuracy, clarity of limitations. Must include: **site outside coverage, search with no results, unavailable data service, designation with no matching passage.** Suitable CRS; state units. | `tests/acceptance/queries_ar.csv` + reference answers + `verification_results.csv`; EPSG:28191 for all distances/areas. |
| M8 | **Deliverables**: (1) MCP server + tool source, (2) RAG document index, (3) PCBS data import + geography crosswalk, (4) working chat-and-map prototype, (5) setup guide documenting data sources and inputs, (6) test set with verification results. | Section 6 checklist. |
| M9 | Credit OpenStreetMap contributors in the interface; use a **dated** OSM extract; count a school point inside its grounds polygon as **one** school. | Basmala's OSM layer already de-duplicates (231) and is dated (2026-12-02); credit line in UI. |

### 1.2 Recommended (in the brief, not strictly required by the deliverables)

- Follow-up context retention ("change the distance to 800 m…") — *tested in M7 via follow-up queries, so effectively required*; implemented by keeping the study area and parameters in the chat state.
- Reporting in dunums as well as m²/km².
- Showing source dates for every figure (PCBS and school layers).

### 1.3 Optional / not required for us

- Parcel lookup, neighbourhood summaries, routing (brief: "add … as the required data become available") — **future work**; no parcel/neighbourhood/network data in our scope.
- The 26 example questions and the 6 integrated questions — **examples for the Ramallah land-use pilot**, not a checklist; we write our own 20–30 domain questions (M7) that exercise the same tool categories.
- A written final report — **not listed as a deliverable**. The setup guide + methodology document + discussion slides replace it.
- All v1 optional items (ICON-EU comparison, `pct_S90`, screening matrix, West Bank extension, OSM "new schools" list).

### 1.4 Conflict check with our approved decisions

| Area | Conflict? | Resolution |
|---|---|---|
| Methodology T1–T10 (S, FHI, I1/I2, Ia, NoData, rainfall, grid) | **None** — the brief does not prescribe any hydrological method. | Our pipeline is the "GIS engine" behind the tools. |
| T6 primary schools MoE 2015 vs. brief's "mapped schools" (OSM) | Minor | Keep MoE as primary; expose OSM as a second catalogue layer (`source=osm`) for distance searches and credit — no merging (T6 respected). |
| T10 no risk score / warning | None | The brief also asks to report limitations; tool answers use "screening" wording. |
| Pilot area Ramallah vs. Nablus | **None (confirmed 11 Dec)** | Ramallah is only "a candidate"; our topic was suggested by the professor. |
| GeoMOLG data | None | The brief requires confirming access before use — consistent with T6 (no token). |

### 1.5 Confirmations (all resolved on 11 Dec 2026)

| ID | Question | Resolution |
|---|---|---|
| C1 | Does our domain satisfy the brief? | Yes: the Ramallah questions are examples; our topic was suggested by the professor. |
| C2 | Which LLM? | **Local model with Ollama (professor's oral requirement, 16 Dec 2026; replaces "free choice, paid API acceptable").** Choice and measurements: `docs/MODEL_EVALUATION.md`. |
| C3 | Discussion date | **Sunday 20 Dec 2026**, booked. |

---

## 2. Repository state (re-checked today)

- `main` = `b9d302d` (Basmala's work merged, PR #1). `origin/basmala` = `86064d2` (**behind** `main` — Basmala must update her branch from `main` before new work). Local `zaina` = `main`.
- Untracked: 5 docs (`docs/MEETING_2026-12-11_DECISIONS.md` and 4 others) and **the two course PDFs in the repository root**.
- Status of every item, the inconsistencies found and the outputs to regenerate after the FHI fix: `docs/PROGRESS_REVIEW.md`.

**Meeting documentation (your instruction):** `docs/MEETING_2026-12-11_DECISIONS.md` **keeps its filename**. Inside it, only state the facts: meeting held Sunday 6 Dec 2026 with Dr. Shadeed and Dr. Hijazi, documented 11 Dec 2026, professor decisions P1–P3. Team decisions go into a **separate new file** `docs/TEAM_DECISIONS_2026-12-11.md`.

---

## 3. Revised roadmap

Phases follow real dependencies. **Owner**: Z = Zaina, B = Basmala. **Hours** = active work. **Priority**: E essential, R recommended, O optional. Requirement IDs (M1–M9) and decisions (T1–T10) are referenced where relevant.

```
Phase 0 Foundation ─► Phase 1 Base data ─► Phase 2 Runoff module ─► Phase 3 Rainfall ─► Phase 4 Runoff raster ─┐
        │                     │ (H1,H2)            │ (H3 TEST rasters)                                           │
        │                     └──► Phase 5 School indicators I1+I2 (on TEST, then real) ◄──────────────────────┘
        ├──► Phase 6 PCBS import + crosswalk (B) ──┐
        ├──► Phase 7 RAG index (B) ────────────────┼──► Phase 8 MCP server (Z) ─► Phase 9 Agent + UI (Z agent, B UI)
        └──► Layer catalogue (B) ──────────────────┘                                   │
                                                         Phase 10 Acceptance tests ◄───┘ ─► Phase 11 Deliverables
```

### Phase 0 — Foundation

**0.1 Git sync and working rules** — Owner: Both · Hours: Z 0.5, B 0.5 · Priority: E
- Objective: both work from current `main` on their own branches.
- Inputs/dependencies: `main` b9d302d. None.
- Tasks: Basmala updates `basmala` from `main` (`git switch basmala`, `git merge origin/main`); Zaina stays on `zaina`. Move the two course PDFs to `docs/course/` (commit them or ignore them — your choice). Untrack `docs/sunday_meeting_brief.pdf`. Rule: PR into `main` only after the other person reviews.
- Files: `docs/course/*.pdf`, `.gitignore`.
- Outputs: both branches = `main`; course documents in one place.
- Outcome: no divergence; every later PR is small and reviewable.
- Validation/completion: [ ] `git log` shows both branches at `main` [ ] PDF untracked [ ] rule written in `DECISIONS.md`.

**0.2 Decision documentation (lean)** — Owner: Z (B reviews) · Hours: Z 2, B 0.5 · Priority: E
- Objective: record what is decided before coding (full polish in 11.1).
- Inputs: this roadmap, decision review, team approvals.
- Tasks: create `docs/TEAM_DECISIONS_2026-12-11.md` (T1–T10, assumptions A1–A7, optional, future, uncertainties, C1–C3); update the meeting file's content (date fact, P1–P3 only, pointer to team decisions; **filename unchanged**); short header updates in `DECISIONS.md`, `METHODOLOGY.md`, `PLAN.md` ("superseded by roadmap v2").
- Files: new `TEAM_DECISIONS_2026-12-11.md`; modify `MEETING_2026-12-11_DECISIONS.md` (content only), `DECISIONS.md`, `METHODOLOGY.md`, `PLAN.md`.
- Outputs: 1 new + 4 updated docs.
- Outcome: one written source of truth; professor vs. team decisions kept separate.
- Validation/completion: [ ] every decision in exactly one category [ ] meeting file name unchanged [ ] Basmala approved the PR.

**0.3 Project skeleton and dependencies** — Owner: Z · Hours: Z 1, B 0.25 (reinstall) · Priority: E
- Objective: shared code location and all libraries known up front.
- Tasks: `src/__init__.py`, `src/config.py` (paths, `CRS="EPSG:28191"`, FHI breaks/labels, window 24 h, coverage thresholds, dunum = 1,000 m²); `tests/conftest.py`; add to `requirements.txt` (installed after approval): `scipy`, `pytest`, `mcp`, `streamlit`, `streamlit-folium`, `folium`, `sentence-transformers` (multilingual embeddings), `pypdf` or `pymupdf`, `pyyaml`, no LLM SDK (Ollama is called over local HTTP, C2).
- Files: new `src/config.py`, `tests/conftest.py`; modify `requirements.txt`.
- Outputs: package skeleton; updated requirements.
- Outcome: both machines can run every later step without surprises.
- Validation/completion: [ ] `pytest` runs on both machines [ ] `import src.config` works [ ] `streamlit hello` runs.

**0.4 Exploratory labels** — Owner: Z (nb 03), B (nb 14) · Hours: 0.25 each · Priority: E
- Tasks/outputs: one markdown cell each: nb 03 §Z5 "out of scope (P3), exploratory"; nb 14 "exploratory, uses best_match, not used in results (T7)".
- Completion: [ ] both labels present.

### Phase 1 — Base data

**1.1 Raster reader `src/grid.py`** — Owner: Z · Hours: 1.5 · Priority: E
- Objective: one correct way to read S/FHI and check alignment.
- Inputs: `wb_S.tif`, `wb_fhi.tif`, `raster_facts.csv`. Depends on 0.3.
- Tasks: `read_raster` (EPSG:28191 assigned, NoData → NaN, float64), `master_profile`, `assert_on_master_grid`, `cell_of(x, y)`.
- Files: new `src/grid.py`, `tests/test_grid.py`.
- Outputs: module + tests. Outcome: misaligned inputs are impossible to miss.
- Validation/completion: [ ] S 563,470 valid, 90–946; FHI 562,026 valid, 1.83–7.51; identical transforms [ ] tests green.

**1.2 FHI classification fix `src/fhi.py`** — Owner: Z · Hours: 2.5 · Priority: E
- Objective: T2 exactly (round to 2 decimals, value = break → lower class).
- Inputs: `wb_fhi.tif`, breaks 3.77/4.63/5.13/5.65, Table 4 (Shadeed 2019). Depends on 1.1.
- Tasks: `classify_fhi`; nb 02 uses it; write `results/fhi_breaks.json` (method: Jenks recomputed on all cells, numbers not published in the paper), `results/fhi_class_check_table4.csv`, `maps/fhi_classes.png`; remove `_provisional` files.
- Outputs: module, JSON, check table, map.
- Outcome: FHI classes reproduce Dr. Shadeed's method and published areas, used identically everywhere.
- Validation/completion: [ ] 5.6499996 → 4, 5.6500001 → 4, 5.66 → 5, NaN → 0 [ ] WB shares 7.73/15.09/28.17/36.59/12.43 % [ ] district mean difference ≤ 1 pp.
- **Handoff H1 → B** (Sat midday): `src/fhi.py`.

**1.3 COD-AB version check** — Owner: B · Hours: 0.5 · Priority: R
- Objective: keep the existing boundary version with evidence (T9).
- Inputs: her 5 Dec `pse_admin2.shp`; the 8 Dec version. Already known: same version 1, valid from 2023-10-19, Nablus 605 km², 323 MoE schools either way, old codes kept in `srcid` (`PS0115`).
- Tasks: symmetric-difference area of Nablus; school selections compared; record in `DATA_SOURCES.md`.
- Outputs: `results/codab_version_check.csv`. Outcome: reproducible, documented boundary.
- Completion: [ ] difference ≤ 0.1 km² and no school changes side → keep old version (documented).

**1.4 Primary school layer** — Owner: B · Hours: 3 · Priority: E
- Objective: clean primary layer (T6) usable by tools.
- Inputs: MoE 2015 shapefile, Nablus boundary, OSM clean layer. Depends on 1.3.
- Tasks: fix nb 13 append bug and duplicate row; add `authority_inferred` (A5), `locality_name`, `locality_code` (present for 93 of 323), `x/y` EPSG:28191, `row/col`; duplicate and coverage checks; MoE↔OSM match table (≤ 150 m, no merging); limitations text.
- Files: modify nb 13; new `data/processed/schools_primary_moe2015.gpkg`, `results/schools_moe_osm_match.csv`; fix `results/school_counts_nablus.csv`.
- Outcome: a defensible primary list with known age and gaps, plus an independent cross-check.
- Validation/completion: [ ] 323 rows, 323 unique codes, all on valid cells [ ] nb 13 re-runs twice without duplicate rows.
- **Handoff H2 → Z** (Sat midday): layer path + schema.

**1.5 Regenerate school FHI classes** — Owner: B · Hours: 1.5 · Priority: E
- Depends on H1, 1.4. Tasks: nb 12/13 use `classify_fhi`; re-run; `results/fhi_class_changes_schools.csv`.
- Outcome: school classes consistent with the raster.
- Completion: [ ] exactly 10 OSM + 10 MoE schools move down one class [ ] `DECISIONS.md` counts updated.

### Phase 2 — Runoff module

**2.1–2.3 `src/runoff.py`, tests, TEST rasters** — Owner: Z · Hours: 4.5 · Priority: E
- Objective: reuse the validated equation (T4) from one tested module; unblock Basmala.
- Inputs: nb 03 function, `runoff_hand_checks.csv`, `runoff_scenarios.csv`. Depends on 1.1.
- Tasks: NaN-aware `scs_runoff(R, S)`; `runoff_raster`; `write_raster` with run tags; nb 03 imports it; tests (6 hand checks, threshold R = 0.2S → 0, R < Ia → 0, 0 ≤ Q < R, monotonicity, NaN → NaN never 0, grid mismatch → error, uniform 80 mm mean Q = 5.34 mm); write `TEST_wb_R/Q_uniform50/80.tif`.
- Files: new `src/runoff.py`, `tests/test_runoff.py`, `data/processed/runoff/TEST_*.tif` (+ meta).
- Outputs: module, ≥ 10 tests, 4 TEST rasters.
- Outcome: a trusted runoff engine for notebooks, tools and the UI; Basmala can build I1/I2 now.
- Validation/completion: [ ] all tests green [ ] TEST mean Q at 80 mm = 5.34 mm.
- **Handoff H3 → B** (Sat evening): TEST rasters.

### Phase 3 — Rainfall (critical path)

**3.1–3.4 ECMWF IFS rainfall on the master grid `src/rain.py`, nb 04** — Owner: Z · Hours: 9 · Priority: E
- Objective: spatially distributed forecast R on every valid cell (T7, T8), reproducible and archived.
- Inputs: Open-Meteo docs; master grid. Depends on 1.1 (3.1 can start any time).
- Tasks: confirm `models=ecmwf_ifs` = IFS HRES 9 km and the source of the forecast initialisation time; ≈ 3 km lattice (A6), batched requests with retries; archive raw JSON + manifest (model, init, request time UTC, parameters, window); de-duplicate returned grid points; window sum (24 h, configurable); project to EPSG:28191; nearest grid point via `cKDTree`; write R raster + grid-point-ID raster + meta; **offline mode** (rebuild from archive — also needed for the "unavailable data service" test); spot-check 3 schools vs direct API calls; limitations text ("no new resolution is created").
- Files: new `src/rain.py`, `notebooks/04_rainfall_grid.ipynb`, `tests/test_rain.py`, `data/external/openmeteo/<run>/…`, `data/processed/rain/wb_R_ecmwf_ifs_<init>_24h.tif` (+ ID raster, meta), `maps/rain_R_<run>.png`.
- Outputs: archived forecast, aligned R raster, metadata, tests, map.
- Outcome: real forecast rainfall linked to every valid cell of the original grid, ready for the runoff equation; demo works without internet.
- Validation/completion: [ ] every R value equals a downloaded total [ ] distinct values = unique grid points [ ] grid check passes [ ] spot checks equal to 0.1 mm [ ] offline rebuild identical.
- **Handoff H4 → B**: R raster + meta.

### Phase 4 — Runoff raster

**4.1 Runoff from the real forecast, nb 05** — Owner: Z · Hours: 2.5 · Priority: E
- Depends on 3.x, 2.1. Tasks: `Q = scs_runoff(R, S)`; write raster + meta; summary (cells with Q > 0, mean, max, Nablus vs WB); R/S/Q maps; `run_uniform(mm)` scenarios for demos (because a dry forecast gives Q ≈ 0 everywhere).
- Files: new `notebooks/05_runoff_from_forecast.ipynb`, `data/processed/runoff/wb_Q_ecmwf_ifs_<init>_24h.tif`, `results/runoff_summary_<run>.csv`, `maps/runoff_Q_<run>.png`.
- Outcome: a cell-by-cell runoff map for a real forecast, each cell with its own S.
- Validation/completion: [ ] Q ≤ R; Q = 0 where R ≤ 0.2S; NaN exactly where inputs NaN [ ] 5 cells recomputed by hand [ ] uniform run reproduces regression values.
- **Handoff H5 → B**: Q raster + meta.

### Phase 5 — School indicators (I1 + I2 + final table, one notebook)

**5.1 I1, I2 and the screening table `src/schools.py`, nb 15** — Owner: B · Hours: 7 (I1 2.5, I2 3, table 1.5) · Priority: E
- Objective: every school's R, S, Q, FHI value/class (I1) and runoff generated within 250/500 m (I2), in one table (T3, T10).
- Inputs: H2 layer, H1, H3 (TEST) then H5 (real), S raster.
- Tasks: `sample_cells` with `data_status`; `neighbourhood_stats(radius)` over cell centres within 250/500 m (21/81 cells): `Q_mean`, `Q_max`, `pct_runoff`, `n_valid`, `pct_valid`, `status` (≥ 80 % ok, 50–80 % partial, < 50 % insufficient); one I1-vs-I2 table (distinct values, ties, rank correlation); join → `school_screening_nablus_<run>.csv/.gpkg`; data dictionary. Wording: "runoff generated within".
- Files: new `src/schools.py`, `tests/test_schools.py`, `notebooks/15_school_screening.ipynb`, `results/school_screening_nablus_<run>.csv`, `data/processed/school_screening_nablus_<run>.gpkg`, `docs/DATA_DICTIONARY.md`.
- Outputs: module, tests, screening table/layer, dictionary.
- Outcome: a complete school screening dataset — the data behind the school tools.
- Validation/completion: [ ] 5 schools checked by hand in QGIS [ ] `Q == scs_runoff(R, S)` every row [ ] window counts 21/81 [ ] synthetic tests with known answers [ ] I1-vs-I2 on TEST-50 mm reproduces the review (5 / 88 / 203 distinct values).
- **Handoff H6 → Z**: `src/schools.py` + screening table.

**5.2 School maps** — Owner: B · Hours: 1 · Priority: E — schools by FHI class, by I1 Q, by I2 `Q_mean_500` (`maps/final_schools_*.png`). Completion: [ ] title, legend, units, source, run, CRS on each.

### Phase 6 — PCBS import and geography crosswalk (M5, M8-3)

**6.1 PCBS tables + crosswalk + indicator function** — Owner: B · Hours: 7 · Priority: E
- Objective: a structured, cited PCBS table the tool can query by indicator, geography and period.
- Inputs: PCBS schools-by-authority table (already downloaded); download: basic-stage enrolment by governorate/year; locality population projections for Nablus governorate localities (2017–2026). Brief links these PCBS products.
- Tasks: tidy long table `indicator, geography_level, geography_code, geography_name_ar/en, period, value, unit, data_type (census/projection/administrative), source_title, source_url, accessed`; `crosswalk_geography.csv`: governorate (PCBS ↔ COD-AB `srcid` PS0115 ↔ `PSE.001.004`), localities (PCBS code ↔ MoE `locid` for 93 schools; verified Arabic-name match for the other 230, each match reviewed, unmatched flagged); `src/pcbs.py: indicator(indicator, geography, period)` returning value/unit/link/data type or a flag for unavailable/incompatible geography; import script.
- Files: new `src/pcbs.py`, `scripts/import_pcbs.py`, `data/processed/pcbs/pcbs_indicators.csv`, `data/processed/pcbs/crosswalk_geography.csv`, `tests/test_pcbs.py`.
- Outputs: import script, tidy table, crosswalk, function, tests.
- Outcome: statistics can be linked to our schools and areas at their published geography, with sources — a required deliverable.
- Validation/completion: [ ] 5 values checked against the PCBS publications [ ] every locality in the school layer either matched or flagged [ ] incompatible-geography test (e.g. drawn polygon → "published at governorate level") passes.

### Phase 7 — RAG document index (M6, M8-2)

**7.1 Corpus, index, retrieval** — Owner: B · Hours: 8 · Priority: E
- Objective: cited passages for methodology and definition questions.
- Inputs: PDFs (Shadeed 2010/2019/2023, NRCS NEH 630 Ch. 10), `METHODOLOGY.md`, limitations, `DATA_SOURCES.md`.
- Tasks: page-aware chunking (≈ 300–500 words, metadata: document, title, page, section); multilingual embeddings (e.g. a multilingual sentence-transformers model) stored as NumPy + JSON (no vector database); `search_documents(query, k)` returning passage, document, page, score; a "no relevant passage" threshold; retrieval test of 10 questions (Arabic and English).
- Files: new `src/rag.py`, `scripts/build_rag_index.py`, `rag/corpus/`, `rag/index/` (embeddings + chunks.jsonl), `tests/test_rag.py`.
- Outputs: document index + search function + test.
- Outcome: the assistant can explain FHI classes, SCS-CN, the data and the limits — and cite the page.
- Validation/completion: [ ] 8/10 test questions return the right document and page in top 3 [ ] off-topic query returns "no matching passage".

**7.2 Layer catalogue (M1)** — Owner: B · Hours: 2 · Priority: E
- Tasks: `catalogue/layers.yaml` — per layer: id, name (ar/en), source, licence, coverage, CRS, resolution, fields/units, version/date, query capability (point, distance, area, aggregate), file path. Layers: FHI, FHI class, S, R (run), Q (run), MoE schools, OSM schools, school screening, Nablus boundary, PCBS table.
- Outcome: tools and users can discover layers and their limits. Completion: [ ] every layer used by a tool is listed; YAML loads in a test.

### Phase 8 — MCP server (M2, M8-1)

**8.1 Read-only MCP server with 11 tools (12 since 14 Dec, see the revision below)** — Owner: Z · Hours: 16 (22 since 14 Dec: Part A 13 + Part B 9) · Priority: E
- Objective: expose the analysis through MCP exactly in the brief's tool categories.
- Inputs: `src/*` modules, catalogue (7.2), screening table (H6), PCBS (6.1), RAG (7.1). Depends on Phases 4–7 (tools can be built on TEST data first).
- Tasks — tools (all distances/areas in EPSG:28191; every result has `units`, `sources`, `crs`, `limitations`, and GeoJSON geometry where relevant):

| Tool | Brief category | Input → output |
|---|---|---|
| `list_layers`, `describe_layer` | layer discovery | → catalogue entries |
| `resolve_study_area` | study-area selection | place name / point / GeoJSON polygon / buffer → area id, geometry, area; **ambiguous names → candidate list** (drives the clarifying question); outside coverage → flag |
| `point_query` | point query | point → FHI value + class, S, R, Q at the cell, run id; NoData → "unavailable" |
| `schools_near` | distance search | point/area + distance (m) + `source=moe2015|osm` → schools, straight-line distances, geometry |
| `schools_in_area` | polygon intersection | study area → schools with I1/I2 indicators |
| `area_by_class` | area calculation | study area + layer (`fhi_class`, `runoff_gt0`) → m², dunums, km², %, area outside coverage |
| `aggregate` | aggregation | group by locality / directorate / FHI class → counts, mean Q, etc. |
| `school_profile` | point query (feature) | school id or name (ar/en) → full I1 + I2 profile |
| `runoff_scenario` | analysis | `forecast` (archived run; optional refresh with offline fallback) or uniform mm → summary |
| `pcbs_indicator` | statistics (M5) | indicator, geography, period → value, unit, link, data type / incompatibility flag |
| `search_documents` | document retrieval | query → passages with document + page |

- Unit tests call each tool function directly; check with MCP Inspector.
- Files: new `mcp_server/server.py`, `mcp_server/tools/*.py`, `tests/test_mcp_tools.py`, `docs/MCP_TOOLS.md` (schemas + examples).

**Revision of 14 Dec (approved by Zaina; details in `docs/REQUIREMENTS_TRACEABILITY.md`):** 13 tools, split in two parts (the table above has 12 rows because `list_layers` and `describe_layer` share one row; count corrected 15 Dec, finding F10.10).
- **Part A (Z, ≈ 13 h):** `search_places` (new: local gazetteer of governorates, localities and schools, Arabic + English, no online geocoder), `resolve_study_area`, `point_query`, `runoff_scenario`, `area_by_class` (+ G1: area within / beyond X m of schools; + G2: class polygons for the map), `schools_near`. Also: one response format (`simple` / `technical`, units, bilingual field descriptions, sources, freshness, limitations, disclaimer), forecast pointer + cache reload (prepares 8.2), `docs/MCP_TOOLS.md`. Log: `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`; review: `docs/MCP_PART_A_REVIEW.md`. **Corrections of 15 Dec (Stage 4, independent review findings F01–F10):** `docs/MCP_PART_A_FIXES.md` (shared forecast-bundle validator `src/forecast_bundle.py`, also used by `screening_for_run`; exact rain-window stamps; layer-specific coverage; named denominators; all / displayed school summaries; `< 0.001 mm` display; search counts; `internal_error`; F08 data part deferred until the PCBS files are received).
- **Part B (Z, ≈ 9 h, after H7 / H8 / catalogue):** `school_profile` (two-part assessment card, T13), `schools_in_area` (T14 sorting), `aggregate`, `list_layers` / `describe_layer`, `pcbs_indicator`, `search_documents`.
- Rainfall input of every runoff tool: `forecast` or a hypothetical `scenario_mm` (0–500 mm: input check only, not a hazard threshold). Static FHI and modelled runoff stay in separate result blocks (T10).

- Outputs: MCP server source, tests, tool documentation.
- Outcome: every required GIS operation is available to any MCP client — deliverable 1.
- Validation/completion: [ ] 13 tools callable in Inspector (**Part A: 6 of 6 ✅, 14 Dec**: real MCP client in-process and over stdio, and MCP Inspector 2.19.0 CLI) [x] structured results with units and sources (Part A) [x] errors readable: unknown place, ambiguous place, needs radius, outside coverage, no data, no forecast, no results, too large, data unavailable, internal error (Part A; "service down" is Step 8.2) [x] tests green (303 passed, 14 Dec; 15 Dec after the Stage 4 corrections on `integration-2026-12-15`: 444 collected, 428 passed, 0 failed, 16 skipped — 10 PCBS and 6 RAG tests skipped because their data files have not been received; the baseline stays provisional until they run).
- **Status 14 Dec:** Part A done (see `docs/MCP_PART_A_REVIEW.md`); Part B not started.
- **Status 15 Dec:** Part B done: 13 tools callable through a real MCP client (in-process and stdio) and the MCP Inspector CLI (graphical Inspector not opened); 512 tests passed (`docs/MCP_PART_B.md`). Step 8.2 refresh implemented (`docs/FORECAST_REFRESH.md`).

**8.2 Automatic forecast refresh** — Owner: Z · Hours: 4 · Priority: E (added 14 Dec; essential: the website must not depend on running notebooks)
- `refresh()` (command line, scheduler or app): tomorrow (Asia/Hebron) → latest ECMWF IFS run → skip if already processed → `fetch_run` → `build_rain` → runoff → Basmala's `screening_table` → checks → atomic update of `data/processed/forecast_latest.json`; on failure keep the previous pointer and write a status file; lock against overlapping runs.
- Depends on: Part A (pointer reading), Basmala's final screening-table columns (`runoff_status`, `window_local_date`, `coverage_250/500`). Scheduler type (Windows Task Scheduler vs. in-app background refresh) decided when the website's hosting is known.
- Completion: [ ] skip when up to date [ ] API failure keeps the old pointer [ ] incomplete run rejected [ ] one live run for tomorrow [ ] an archived forecast is never returned as tomorrow's.

### Phase 9 — Assistant and Arabic chat-and-map interface (M3, M8-4)

**9.1 Agent loop (LLM ↔ MCP)** — Owner: Z · Hours: 7 · Priority: E
- Objective: turn Arabic questions into tool calls and short Arabic answers.
- Inputs: MCP server; local LLM through Ollama (professor's oral requirement, 16 Dec 2026), chosen by measurement (`docs/MODEL_EVALUATION.md`).
- Tasks: `assistant/agent.py`: MCP client (stdio) + LLM with tool calling; system prompt rules: answer in Arabic, state units/CRS/sources/dates, use "screening / runoff generated within" wording, **ask one focused question when the place or distance method is ambiguous**, report limitations and missing data; keeps the study area and parameters across follow-ups; returns `{answer_text, map_layers (GeoJSON), table, tool_trace}`. Interface contract agreed with Basmala on Mon.
- Files: new `assistant/` (see `docs/AGENT_ARCHITECTURE.md`), `tests/test_assistant_units.py`, `tests/test_assistant_agent.py`, `benchmark/`.
- Outcome: natural-language access to the analysis with traceable tool use.
- Validation/completion: [ ] 5 smoke queries choose the expected tools [ ] ambiguous query → clarifying question [ ] follow-up keeps the study area.

**9.2 Streamlit chat-and-map UI** — Owner: B · Hours: 12 · Priority: E
- Objective: the working prototype required by the brief.
- Tasks: RTL Arabic layout; chat (`st.chat_input`); Leaflet map (folium + Draw) — click a point, draw a polygon, or type a place; selections passed to the agent; result layers drawn (FHI classes as image overlay, schools, study area); table panel with CSV download; tool trace expander (for verification); OSM/Open-Meteo/ECMWF/Dr. Shadeed credits; built first against a **mock agent** so it does not wait for 9.1.
- Files: new `app/streamlit_app.py`, `app/components.py`.
- Outputs: running prototype.
- Outcome: users can ask, select on the map, and see answer + map + table — deliverable 4.
- Validation/completion: [ ] point and polygon selections reach the agent [ ] map shows returned geometries [ ] table shown when requested [ ] credits visible.

### Phase 10 — Acceptance testing (M7, M8-6)

**10.1 Arabic test set and references** — Owner: B (queries, PCBS and citation references), Z (spatial references in QGIS) · Hours: B 5, Z 4 · Priority: E
- Tasks: 25 Arabic queries: ≈ 10 direct (point lookup, schools within 500 m, FHI class areas in a drawn area, school profile, aggregation by locality), ≈ 5 follow-ups ("change to 800 m", "show in dunums", "zoom to the first locality"), ≈ 4 PCBS (lookup, join, rate e.g. schools per 1,000 residents with both source dates), ≈ 3 RAG (FHI classes meaning, SCS-CN, limitations), **plus the 4 mandatory edge cases** (site outside coverage, no results, Open-Meteo unavailable → archived run reported, question with no matching passage). Reference answers: distances/areas/feature lists computed independently in **QGIS** (EPSG:28191); PCBS values from the publications; citations checked against PDF pages.
- Files: new `tests/acceptance/queries_ar.csv`, `tests/acceptance/reference/` (QGIS exports), `tests/acceptance/qgis_reference.qgz`.

**10.2 Run, score, fix, re-run** — Owner: Both · Hours: Z 3, B 3 · Priority: E
- Tasks: `tests/acceptance/run_acceptance.py` runs all queries through the agent, stores tool traces; score: correct tool selection, spatial accuracy (distances ± 1 m, areas ± 0.5 %), citation accuracy, PCBS accuracy, limitation clarity (yes/no rubric); fix and re-run.
- Outputs: `tests/acceptance/verification_results.csv`, `docs/ACCEPTANCE_REPORT.md` (metrics + failures + fixes).
- Outcome: documented evidence the system is correct — deliverable 6.
- Completion: [ ] 25 queries run [ ] all 4 edge cases pass [ ] metrics reported honestly (failures listed, not hidden).

### Phase 11 — Deliverables and discussion

**11.1 Setup guide and documentation** — Owner: Z (B writes data/PCBS/RAG sections) · Hours: Z 3, B 1.5 · Priority: E
- `README.md` = setup guide (install, data download/Drive, inputs, how to build PCBS/RAG/rain, run MCP server, run app, run tests), `DATA_SOURCES.md` final, `METHODOLOGY.md` final, `PROGRESS_REVIEW.md`, `FUTURE_RESEARCH_*.md` (+ routing, parcels, neighbourhoods, temporal S). Deliverable 5.
- Completion: [ ] Basmala sets up from scratch on a clean clone using only the guide.

**11.2 Slides, demo script, rehearsal, freeze** — Owner: Both · Hours: Z 3, B 3 · Priority: E
- 10–12 slides (problem, data, method, decisions & limits, architecture, demo, test results, future work); demo script using the archived run + one uniform scenario; two rehearsals; tag `v1.0` on `main`.
- Completion: [ ] two timed rehearsals [ ] tag pushed (by Zaina).

### Optional (only after everything above is green)
ICON-EU comparison (Z 2 h), `pct_S90` (B 0.5 h), live-forecast refresh button in UI (Z 1 h), West Bank extension. Not adopted (12 Dec): screening matrix / combined score (T10, T13). Future work: routing / I3 (T15), parcels, neighbourhoods.

---

## 4. Task distribution

### 4.1 Zaina — rasters, rainfall, runoff, MCP server, agent

| Step | Hours |
|---|---|
| 0.1–0.4 Git, lean decision docs, skeleton, label | 3.75 |
| 1.1 grid, 1.2 FHI fix | 4 |
| 2.1–2.3 runoff module, tests, TEST rasters | 4.5 |
| 3.1–3.4 rainfall | 9 |
| 4.1 runoff raster | 2.5 |
| 8.1 MCP server (11 tools) | 16 |
| 9.1 agent loop | 7 |
| 10.1–10.2 QGIS spatial references, test runner, scoring | 7 |
| 11.1–11.2 setup guide, slides, rehearsal | 6 |
| **Total** | **≈ 59.75 h** |

### 4.2 Basmala — schools, PCBS, RAG, catalogue, UI, test set

| Step | Hours |
|---|---|
| 0.1–0.4 sync, review, reinstall, label | 1.5 |
| 1.3 boundary check, 1.4 school layer, 1.5 regen | 5 |
| 5.1–5.2 I1 + I2 + screening table + maps | 8 |
| 6.1 PCBS import + crosswalk | 7 |
| 7.1 RAG, 7.2 catalogue | 10 |
| 9.2 Streamlit UI | 12 |
| 10.1–10.2 Arabic test set, PCBS/citation references, scoring | 8 |
| 11.1–11.2 guide sections, slides, rehearsal | 4.5 |
| **Total** | **≈ 56 h** |

Balance: ≈ 60 h vs ≈ 56 h. If Zaina's Phase 3 slips, Basmala takes the test runner script (10.2, 2 h).

### 4.3 Handoffs

| ID | From → To | What | Planned |
|---|---|---|---|
| H1 | Z → B | `src/fhi.py` | Sat 12, 13:00 |
| H2 | B → Z | primary school layer + schema | Sat 12, 13:00 |
| H3 | Z → B | TEST R/Q rasters | Sat 12, 20:00 |
| H4/H5 | Z → B | real R and Q rasters + meta | Mon 14, 14:00 |
| H6 | B → Z | `src/schools.py` + screening table | Mon 14, 20:00 (TEST version Sun 13) |
| H7 | B → Z | PCBS function + crosswalk | Sun 13, 20:00 |
| H8 | B → Z | RAG `search_documents` + catalogue | Tue 15, 18:00 |
| H9 | Z ↔ B | agent ↔ UI interface contract (`answer(messages, selection) → {text, layers, table, trace}`) | Mon 14, 10:00 (agreed), Wed 16 (connected) |

Rule: code by PR, data by Drive; one line per handoff in `PLAN.md`; the receiver confirms it opens.

### 4.4 Critical path

0.3 → 1.1 → 2.1 → **3.1–3.4 (rainfall)** → 4.1 → 5.1 re-run → **8.1 (MCP server)** → **9.1 (agent)** → integration → 10.2 → 11.2.
Zaina's chain is the critical path. Basmala's work runs in parallel on TEST data and mock interfaces, so she never waits more than a few hours; MCP tools are built on TEST data and switched to the real run on Mon.

---

## 5. Progress and time

### 5.1 Completion (by effort, not by files)

| Block | Done | Remaining | Progress |
|---|---|---|---|
| Scientific foundations (raster checks, CRS, FHI breaks, CN, runoff function, scenarios, school layers, PCBS download, decision reviews) | ≈ 37 h | ≈ 9 h (fixes) | ≈ 80 % |
| Production pipeline (`src` modules, tests, rainfall, runoff raster, I1/I2 table) | ≈ 3 h (reusable logic) | ≈ 27 h | ≈ 10 % |
| Course system (catalogue, PCBS tool, RAG, MCP server, agent, UI) | 0 | ≈ 54 h | 0 % |
| Acceptance testing + deliverables (guide, slides) | 0 | ≈ 26 h | 0 % |
| **Total** | **≈ 40 h** | **≈ 116 h** | **≈ 26 %** |

Official deliverables complete: **0 of 6** (PCBS data partly downloaded; data sources partly documented).
The completed work is mostly **exploratory/validated analysis in notebooks** — it fixes *what* to compute, but no production functionality exists yet.

**Phase 8 re-assessed:** v1 assumed 29 h. The brief requires: catalogue (2), 11 MCP tools (16), PCBS import + crosswalk (7), RAG with pages (8), agent (7), chat-**and-map** UI with selections (12), verified Arabic test set with QGIS references (16), setup guide (4.5) ≈ **72 h** including testing — of which the course-system build itself is ≈ 52–62 h.

### 5.2 Capacity vs. dates (9 h/day each; today ≈ 4 h left)

| Discussion | Working days before it | Capacity each | Essential need each | Verdict |
|---|---|---|---|---|
| Tue 15 Dec | Fri ½ + Sat, Sun, Mon | ≈ 31 h | ≈ 56–60 h | **Impossible** |
| Thu 17 Dec | Fri ½ + Sat–Wed | ≈ 49 h | ≈ 56–60 h | **Not realistic** — even at 10 h/day (≈ 54 h) the essential work does not fit, and there is no time for acceptance testing, which the brief makes mandatory |
| **Sun 20 Dec** | Fri ½ + Sat–Sat | **≈ 76 h** | ≈ 56–60 h | **Realistic** — ≈ 16–20 h each for debugging, integration and rehearsal (≈ 30 % contingency); Sat 19 kept light |

**Recommendation: Sunday 20 December.** It is the only date that allows the mandatory acceptance testing (QGIS-verified results) and an integration buffer. Working 10 h/day does not rescue Thu 17: the extra capacity is used up by the dependency chain (rainfall → runoff → tools → agent → UI → tests), which cannot be parallelised further.

### 5.3 Simplifications that keep requirements and correctness

1. No written final report (not a listed deliverable) → setup guide + methodology + slides.
2. One school notebook (15) for I1 + I2 + final table; I1-vs-I2 = one table.
3. RAG: small corpus, NumPy embeddings, no vector database.
4. UI: Streamlit + folium instead of a custom web front end; built against a mock agent.
5. Rainfall: one archived ECMWF run is the default for tools and demo; live refresh optional.
6. PCBS: only 3 indicator tables needed by our questions.
7. Localities: aggregation by the school's locality attribute — no locality polygons (flagged as a data limit, as the brief allows).
8. Lean docs now (0.2), full docs once at the end (11.1).
9. All v1 optional items stay optional.

### 5.4 Minimum viable project (must exist on 20 Dec)

- **Science:** T1–T10 implemented and tested — FHI classes (fixed rule), one archived ECMWF IFS run on the master grid, Q raster, I1 + I2 (250/500 m) screening table for 323 MoE schools, NoData reported never filled.
- **Course system:** layer catalogue; MCP server with the 11 tools; PCBS import + crosswalk + indicator tool; RAG index with page citations; Arabic chat-and-map prototype (text + point + polygon input, answer + map + table, clarifying questions, follow-ups); 25 Arabic acceptance queries incl. the 4 edge cases, verified against QGIS/PCBS/documents.
- **Docs:** setup guide (README), data sources, methodology with limitations, team decisions, acceptance report; slides.

**Can stay optional / future:** ICON-EU comparison, `pct_S90`, screening matrix, live refresh, West Bank extension, routing, parcels, neighbourhood boundaries, temporal S, flood validation.

---

## 6. Daily schedule (target 9 h/day each; buffer built in)

| Day | Zaina | Basmala | Joint / handoffs |
|---|---|---|---|
| **Fri 11** (≈ 4 h) | 0.2 docs (done) · 0.3 skeleton · 0.4 label — PR when approved | 0.1 sync branch · 0.4 label · 1.3 boundary check · start 1.4 | Sun 20 booked |
| **Sat 12** | 1.1 grid · 1.2 FHI fix → **H1 13:00** · 2.1–2.3 runoff + tests + TEST rasters → **H3 20:00** | 1.4 school layer → **H2 13:00** · 1.5 regen (after H1) · 6.1 PCBS start (downloads, tidy schema) | PRs: Z (grid/fhi/runoff), B (schools) |
| **Sun 13** | 3.1–3.3 rainfall: spec, download, archive, align | 6.1 PCBS + crosswalk → **H7 20:00** · 5.1 I1 on TEST | Evening check-in (15 min) |
| **Mon 14** | 3.4 validate · 4.1 real Q → **H4/H5 14:00** · 8.1 MCP server skeleton + first 4 tools (on TEST) | 5.1 I2 + screening table on TEST, re-run on real → **H6 20:00** · 5.2 school maps · 7.2 catalogue | **H9 interface contract 10:00** · PRs |
| **Tue 15** | 8.1 remaining tools + tests + Inspector | 7.1 RAG corpus, chunking, index, search → **H8 18:00** | PR: MCP server |
| **Wed 16** | 9.1 agent loop + prompts + smoke tests | 9.2 Streamlit UI on mock agent | Evening: connect UI ↔ agent ↔ MCP |
| **Thu 17** | Integration fixes · 10.1 QGIS spatial references · test runner | 10.1 25 Arabic queries + PCBS/citation references · UI polish | End of day: first full acceptance run |
| **Fri 18** | 10.2 fix + re-run · 11.1 setup guide | 10.2 fix + re-run · guide sections · acceptance report | **Feature freeze 20:00** |
| **Sat 19** (light) | Clean-clone test · slides (architecture, results) · rehearsal ×2 · tag v1.0 | Clean-clone setup from guide · slides (data, demo) · rehearsal ×2 | Code freeze 16:00 |
| **Sun 20** | **Discussion** | **Discussion** | |

Planned load: Zaina ≈ 60 h, Basmala ≈ 56 h over ≈ 76 h of capacity each → ≈ 16–20 h buffer each (illness, API problems, LLM quirks, Arabic RTL issues).

---

## 7. Final deliverables checklist

| # | Deliverable | Type | Step | Owner |
|---|---|---|---|---|
| D1 | MCP server and tool source code + `docs/MCP_TOOLS.md` | **Required (brief)** | 8.1 | Z |
| D2 | RAG document index (`rag/`) + build script | **Required (brief)** | 7.1 | B |
| D3 | PCBS data import + geography crosswalk | **Required (brief)** | 6.1 | B |
| D4 | Working Arabic chat-and-map prototype | **Required (brief)** | 9.1–9.2 | Z + B |
| D5 | Setup guide documenting data sources and inputs (`README.md`, `DATA_SOURCES.md`) | **Required (brief)** | 11.1 | Z + B |
| D6 | Test set with verification results (`tests/acceptance/`, `ACCEPTANCE_REPORT.md`) | **Required (brief)** | 10.1–10.2 | Both |
| D7 | Layer catalogue (`catalogue/layers.yaml`) | **Required (brief, impl. req. 1)** | 7.2 | B |
| D8 | Processed rasters: FHI classes, R, Q (+ metadata, archived forecast) | Required (our method) | 1.2, 3, 4 | Z |
| D9 | School screening table/layer (I1 + I2) + data dictionary + FHI-class change log | Required (our method) | 1.5, 5.1 | B |
| D10 | `src/` modules + unit tests (grid, fhi, runoff, rain, schools, pcbs, rag) | Required (quality) | 1–7 | Z + B |
| D11 | Notebooks 01–05 (Z), 11–15 (B), exploratory ones labelled | Recommended | all | Z + B |
| D12 | Maps (FHI classes, R, Q, schools by FHI / I1 / I2) | Recommended (also shown in UI) | 1.2, 4.1, 5.2 | Z + B |
| D13 | Decision records: meeting file (name unchanged), `TEAM_DECISIONS_2026-12-11.md`, `DECISIONS.md`, methodology with references | Required for the discussion | 0.2, 11.1 | Z |
| D14 | Slides + demo script | Recommended (discussion) | 11.2 | Both |
| D15 | ICON-EU comparison, `pct_S90`, screening matrix, live refresh | Optional | — | — |
| D16 | Temporal S, routing/DEM, parcels, neighbourhoods, West Bank extension, flood validation | Future research | `FUTURE_RESEARCH_*.md` | — |

---

## 8. Documentation plan and working rules

| File | Action |
|---|---|
| `docs/MEETING_2026-12-11_DECISIONS.md` | **Keep the filename.** Content: meeting held Sunday 6 Dec 2026, documented 11 Dec 2026; professor decisions P1–P3 only; questions as they stood; pointer to team decisions. |
| `docs/TEAM_DECISIONS_2026-12-11.md` | **New.** Team decisions T1–T10, assumptions, optional, future, uncertainties, confirmations C1–C3, evidence from the decision review. |
| `docs/DECISIONS.md` | Remove "provisional"; pointers to both decision files; FHI rule; P-code note (`PS0115` = `PSE.001.004`, old code kept in `srcid`); Git/PR rule; ownership (Z: rasters, rain, runoff, MCP, agent; B: schools, PCBS, RAG, catalogue, UI). |
| `docs/METHODOLOGY.md` | FHI rule and precision note; I2 spec and coverage rule; rainfall `ecmwf_ifs` (ICON-EU 6.5 km correction); system architecture (MCP server, agent, UI, RAG, PCBS). |
| `docs/PLAN.md` | Replace with a short version of this roadmap + handoff log + daily status. |
| `docs/PROGRESS_REVIEW.md` | Updated status table, inconsistencies, regeneration list, progress estimate. |
| `docs/FUTURE_RESEARCH_TEMPORAL_VARIATION.md` | Add routing/DEM, parcels/neighbourhoods/routing (from the brief), West Bank extension, flood validation, forecast verification. |
| `README.md` | Becomes the **setup guide** (deliverable D5). |
| `docs/DATA_SOURCES.md` | COD-AB version, PCBS tables + links + access dates, Open-Meteo model/run, MoE limitations, OSM date + credit. |
| New | `docs/MCP_TOOLS.md`, `docs/DATA_DICTIONARY.md`, `docs/ACCEPTANCE_REPORT.md`, `catalogue/layers.yaml`, `docs/course/` (the two brief PDFs). |

**Working rules**
1. Zaina works on `zaina`, Basmala on `basmala`, `main` is integration; merge only by PR after the other's review. Zaina commits and pushes her own work (no assistant commits, no AI co-author lines).
2. One step at a time: owner shows outputs + validation → the other checks → both mark it complete in `PLAN.md` → dependent steps start.
3. Constants only in `src/config.py`; never average S/CN as input; never fill NoData; never resample S.
4. Every output carries its run id; every tool answer carries units, sources, dates, limitations.
5. Wording: "screening", "exposure indicator", "runoff generated within …" — never "prediction", "risk score", "warning", "water reaching the school".
6. Status labels in documents: professor decision / team decision / assumption / optional / future / uncertain.

---

## 9. References (additions to v1)

- Course brief: *An AI Assistant for Spatial Analysis and Urban Planning in Palestine* (`Palestine_GIS_MCP_RAG_PCBS_Project_EN.pdf`), and *Integrated GIS Questions for Urban Planning in Palestine* (`Integrated_GIS_Planning_Questions_EN (1).pdf`).
- Model Context Protocol — specification and docs: https://modelcontextprotocol.io ; Python SDK: https://github.com/modelcontextprotocol/python-sdk ; MCP Inspector: https://github.com/modelcontextprotocol/inspector
- Streamlit: https://docs.streamlit.io ; streamlit-folium: https://folium.streamlit.app ; Leaflet.draw (via folium `Draw` plugin): https://python-visualization.github.io/folium/latest/user_guide/plugins/draw.html
- Sentence-Transformers (multilingual models): https://www.sbert.net
- Lewis, P. et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *NeurIPS 2020*. https://arxiv.org/abs/2005.11401
- PCBS publications linked in the brief (locality projections 2017–2026, 2017 census tables, basic-stage enrolment): https://www.pcbs.gov.ps
- OpenStreetMap copyright and licence: https://www.openstreetmap.org/copyright
- All scientific and technical references of v1 §8 remain valid (Shadeed 2010/2019/2023, NRCS NEH 630, Soulis & Valiantzas 2012, Jenks 1967, Kwan 2012, Openshaw 1984, Mass et al. 2002, Roberts & Lean 2008, Open-Meteo, ECMWF, SciPy, rasterio, pyproj, pytest).
