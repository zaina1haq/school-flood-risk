# MCP Part A — morning review

**For:** Zaina (and Basmala for §15) · **Written:** 2026-12-14, 01:39 Asia/Hebron · **Work period:** 2026-12-14 00:58 – 01:39
**Detailed log:** `docs/MCP_PART_A_IMPLEMENTATION_LOG.md` · **Tool contract:** `docs/MCP_TOOLS.md`

Status words used here: **done** (built and tested) · **partial** (some of it done) · **untested** (built, not tested) · **blocked** (waiting for something outside our control) · **planned** (not started, in the plan).

---

## 1. Executive summary

- **MCP Part A is done.** All 6 approved tools work: `search_places`, `resolve_study_area`, `point_query`, `runoff_scenario`, `area_by_class` and `schools_near`. G1 (within / beyond X m of schools) and G2 (map polygons) are included.
- **Tests: 303 passed** (baseline 110 + 193 new), 0 failed, 0 skipped. No existing test was changed, weakened or removed.
- **Protocol checks:** all 6 tools were called through a real MCP client, both inside Python and as a separate process (stdio). They were also called through **MCP Inspector 2.19.0** in its command-line mode. The interactive Inspector web page was **not** opened.
- **QGIS references reproduced:**
  - Nablus 60,507 cells and 605.0 km²;
  - class cells for Nablus and the West Bank;
  - mean Q 0.85 / 6.566 / 13.10 mm;
  - NBL-1145 values;
  - the 21 / 81 I2 cells;
  - both Step 5.1 screening tables (323 schools).
- **Place search:**
  - works offline in Arabic and English (4,070 places);
  - asks the user when a name is ambiguous or misspelt;
  - never invents coordinates, boundaries or PCBS codes.
- **Forecast rule:** "tomorrow" is answered only with tomorrow's run. Today, 14 Dec, there is no run for 15 Dec, so the tools say `no_forecast` and describe the 13 Dec run as ARCHIVED.
- **Git:** nothing staged, committed or pushed. Suggested commands are in §17.
- **What you need to do** (≈ 1–2 h):
  - read this file;
  - do the manual checks in §16, mainly an Arabic-wording check with Basmala and one interactive Inspector session;
  - commit (§17).

## 2. What was completed

| Step | Result |
| --- | --- |
| A0 | Dates corrected (8 places); `mcp` 2.3.0 installed and pinned; course briefs filed; traceability matrix; roadmap revision |
| A1 | One result format (simple / technical, bilingual); glossary; cached data access; forecast discovery, pointer, freshness and cache reload |
| A2 | GeoNames snapshot (dated, checksummed); gazetteer builder; name normalisation and matching; `search_places` |
| A3 | Area descriptors; exact cell-centre circles; coverage; governorates touched; `resolve_study_area` |
| A4 | `point_query` (FHI class and modelled runoff side by side, I2, T13 status) |
| A5 | `runoff_scenario`, `area_by_class`, G1, G2 |
| A6 | `schools_near` (I1 / I2 for groups of schools) |
| A7 | MCP server, protocol tests, Inspector CLI, `MCP_TOOLS.md`, doc updates, this review |

## 3. What is not finished

| Item | Status | Why |
| --- | --- | --- |
| Interactive MCP Inspector session (web page) | **untested** | needs a browser and clicks; the CLI mode was used instead (§11) |
| Arabic wording of messages and glossary | **untested** by an Arabic reader | written by Claude; needs Basmala's or your reading (§16) |
| PCBS locality polygons | **blocked** | availability and reuse terms could not be verified (TLS error on automated access; the HDX dataset gave a 403 error); not used |
| Step 8.2 `refresh()` | **planned** | not part of Part A (approved); Part A only prepares it (§19) |
| Part B tools (6) | **planned** | stop at the end of Part A (approved) |
| 98 of 422 MoE localities without a verified location | **partial** | GeoNames has no matching Arabic name, or the match is ambiguous; they are found by name but cannot be mapped (§8) |

## 4. A0–A7 status

| Step | Status | Start – end | Tests after the step |
| --- | --- | --- | --- |
| Baseline | — | 00:58 | 110 passed |
| A0 | done | 00:58 – 01:01 | 110 |
| A1 | done | 01:01 – 01:09 | 134 (+24) |
| A2 | done | 01:09 – 01:15 | 191 (+57; +1 more at the end = 58) |
| A3 | done | 01:15 – 01:19 | 230 (+39) |
| A4 | done | 01:19 – 01:23 | 257 (+27) |
| A5 | done | 01:23 – 01:26 | 287 (+30) |
| A6 | done | 01:26 – 01:28 | 297 (+10) |
| A7 | done | 01:28 – 01:39 | 302 (+5), then 303 (one more A2 test) |

## 5. Architecture and file structure

```
mcp_server/
  __init__.py          imports src first (PROJ fix), package docstring
  server.py            MCPServer, 6 tools, stdio  ->  python -m mcp_server.server
  responses.py         result format, error codes, limitations, disclaimer, sources
  glossary.py          plain English/Arabic descriptions of terms
  data.py              cached layers, forecast runs (pointer, discovery, freshness), rain context
  gazetteer.py         name normalisation, index, matching
  areas.py             area descriptors, cell masks, coverage, outlines
  layers.py            G1 school-distance mask, G2 cell polygons, size limit
  tools/
    search_places.py   study_area.py   point_query.py   area_tools.py   schools_near.py
scripts/build_gazetteer.py            builds data/processed/gazetteer/gazetteer.csv (+ .json report)
tests/test_mcp_*.py                   7 files, 193 tests
data/external/geonames/2026-12-13/    GeoNames snapshot + manifest (git-ignored)
```

**Data flow:**
1. A request arrives through MCP and goes to the tool function.
2. The place, area or location is resolved: gazetteer → area or location → cell mask.
3. The rain context is built (forecast run or scenario).
4. The **validated `src/` functions** compute the values: `polygon_mask`, `classify_fhi`, `runoff_summary`, `i1_values`, `neighbourhood_stats`, `runoff_status`, `window_offsets`.
5. `responses.ok()` builds the answer, and the JSON result is sent back.

The tools keep no state between calls (stateless). The layers are cached in memory, and forecast runs are cached by file time.

## 6. Each new file explained

| File | What it is for |
| --- | --- |
| `mcp_server/responses.py` | Every answer has the same parts. Limitations, the disclaimer and source credits live in one place, so two tools never word them differently. A tool cannot use an unknown error code or limitation. |
| `mcp_server/glossary.py` | 21 terms (FHI, class, S, Ia, R, Q, status, coverage, …) with plain English and Arabic explanations, so users do not need GIS words. |
| `mcp_server/data.py` | Loads the rasters and layers once. Picks the forecast run: tomorrow only, archived only on request. Re-reads the pointer on every call. Reloads a run when its file changes. |
| `mcp_server/gazetteer.py` | Makes spellings comparable (Arabic letters, accents, "al-", "ال"). Finds places in 5 tiers, from exact to fuzzy. Only an exact, unique match is accepted automatically. |
| `scripts/build_gazetteer.py` | Builds the place table from COD-AB, the MoE list and GeoNames. Links MoE localities to GeoNames points only when name and distance agree. Writes a build report with counts. |
| `mcp_server/areas.py` | Turns "Nablus", "1 km around Beit Furik", a clicked point or a drawn polygon into a set of 100 m cells, with checks (radius required, invalid polygons, outside coverage). |
| `mcp_server/layers.py` | G1: cells near any school, counted once. G2: class or runoff cells dissolved into polygons, with a size limit. |
| `mcp_server/tools/*.py` | The 6 tools (`area_tools.py` holds both `runoff_scenario` and `area_by_class`). |
| `mcp_server/server.py` | Publishes the 6 tools over MCP, with descriptions and rules for the agent. |
| `tests/test_mcp_*.py` | 193 tests (§11). |
| `docs/MCP_TOOLS.md` | The contract for the agent and the website (inputs, outputs, errors, examples). |

## 7. Each tool explained (short; full detail in `docs/MCP_TOOLS.md`)

- **`search_places`:** "Where is X?" Gives one certain place, a choice list, or "not found". It also suggests names while the user types (autocomplete).
- **`resolve_study_area`:** checks an area (governorate, place + distance, point + distance, polygon, whole study area) and returns its size, data coverage, the governorates it touches and its outline.
- **`point_query`:** "What do the data say here?" Returns the susceptibility class of the 100 m cell and, separately, tomorrow's (or a scenario's) rain, Ia, runoff, the runoff within 250 / 500 m and the T13 status.
- **`runoff_scenario`:** runoff over an area: % and km² with runoff, mean and maximum values, volume. Optional split near / far from schools, optional map of runoff cells.
- **`area_by_class`:** km², dunums and % of each susceptibility class in an area. Optional split near / far from schools, optional class map.
- **`schools_near`:** schools within a given distance, nearest first, each with its class and (if chosen) runoff status, plus counts.

## 8. Geocoding datasets and measured coverage

| Source | Rows used | Coverage measured |
| --- | --- | --- |
| COD-AB ADM2 | 17 governorates (polygons) | Arabic names added by hand (COD-AB v1 has none); Gaza governorates flagged outside the study area |
| MoE schools 2015 | 2,359 schools | 2,351 on a valid data cell; 247 without a PCBS locality code (230 in the Nablus directorate); 229 with Latin text in the Arabic-name field (shown as no Arabic name, original kept as an alias); all 323 primary-layer schools found |
| MoE localities (from the school list) | 422 (PCBS code + Arabic name) | **324 (77 %) linked** to a GeoNames location; 83 without an Arabic name match; 9 without a name in the source; 4 ambiguous; 2 too far. **Nablus: 23 of 26** (missing: بيتا — GeoNames has no Arabic name for Beita; حوارة — two GeoNames records within 3 km; one more without a name match) |
| GeoNames PS (CC BY 4.0, snapshot 2026-12-13) | 1,272 populated places (class P) | 1,135 in the study area; 885 with an Arabic name; codes PPL 823, PPLX 208, STLMT 193, … (unchanged) |
| PCBS locality polygons | not used | **blocked**: availability and reuse terms not verified |

**Known name gaps (data, not code):**
- English "Beita" resolves to GeoNames "Baytā at Taḩtā", because GeoNames lists "Beita" as one of that record's names.
- Nablus city has no MoE locality code, so "نابلس" offers the governorate or the GeoNames city point.

## 9. Decisions made during implementation (all within the approved plan)

1. Only an exact, unique name match is accepted automatically. Variants, prefixes, partial words and fuzzy matches are always offered for confirmation.
2. A locality gets a location only if one GeoNames place has the same Arabic name **and** lies within 3,000 m of one of the locality's schools. Otherwise it stays without coordinates. (The 3,000 m is a matching check, not a hazard value.)
3. A GeoNames place linked to a locality is hidden from results (shown once, through the locality). Settlements (STLMT) are kept and shown last. GeoNames data are not altered.
4. Circles use the exact distance from cell centres; around a school the centre is the school's cell centre (= I2). User points use the point itself.
5. No radius or distance is ever assumed (`needs_radius`). A radius given with a governorate or polygon is refused, not ignored.
6. Input limits (checks only, not hazard values):

   | Input | Limit |
   | --- | --- |
   | `radius_m` | ≤ 20,000 m |
   | `school_distance_m` | ≤ 5,000 m |
   | `scenario_mm` | 0–500 mm |
   | polygon | ≤ 10,000 vertices |
   | map geometry | ≤ 50,000 vertices |

7. The study area is every cell where S **or** FHI has data (563,636 cells). Each tool counts the cells valid for its own layer, so the West Bank class areas equal the validated counts. Coverage uses cells where both layers are valid.
8. Tomorrow-only forecasts: an archived day only on explicit request, labelled ARCHIVED. Runs from before T11 are ignored. The pointer file is preferred; an invalid pointer gives a warning and is not used.
9. The T13 status is used for any point, with the same rules. School lists give counts only (no ranking, no score).
10. `mcp_server/__init__.py` imports `src` first, so the PostGIS PROJ fix of Step 1.1 always applies.

No decision changed a scientific method, a threshold or a team decision (T1–T15, A1–A7).

## 10. Scientific and spatial validation

| Check | Reference | Result |
| --- | --- | --- |
| FHI class from `classify_fhi` vs `wb_fhi_class.tif` | identical | identical (all valid cells) |
| West Bank class cells | 43,425 / 84,800 / 158,312 / 205,640 / 69,849 | equal |
| Nablus cells, area | 60,507; 605.0 km² (QGIS §7) | 60,507; 605.017 km² planar |
| Nablus class cells | 0 / 1,505 / 14,380 / 34,777 / 9,845 | equal |
| Nablus mean Q at 50 / 80 / 100 mm | 0.85 / 6.566 / 13.10 (QGIS §6) | 0.85 / 6.566 / 13.10 |
| Nablus 12 Dec forecast R | max 2.7, mean 1.174 | equal |
| NBL-1145 | cell 365/356, FHI 6.99, class 5, S 90, Ia 18, R 0.9, Q80 25.289 | equal |
| NBL-1024 / 1257 / 1001 | QGIS hand check | equal |
| 323 schools, 2 screening tables (80 mm, 12 Dec) | Step 5.1 CSVs | equal (class, S, R, Q, Q_mean_500, pct_runoff_250, status_500) |
| I2 windows | 21 / 81 cells | same cells (not only the same count) |
| G1 union mask | independent exact circles around 323 schools | identical |
| G2 polygons | counted cells | area per class = cells × 10,000 m² |
| `schools_near` selection | independent geopandas distance selection | identical |
| 2 km × 2 km polygon | 400 cells | 400 |

## 11. Complete test results

**Baseline (00:58): 110 passed.** **Final (01:39): 303 passed**, 0 failed, 0 skipped, 12.6 s (`.venv\Scripts\python -m pytest -q`).

| File | Tests | First run | Final |
| --- | --- | --- | --- |
| `test_mcp_data.py` | 24 | 24 passed | 24 passed |
| `test_mcp_search.py` | 58 | 56 passed, 1 failed (bug in code: numpy boolean check, fixed) | 58 passed |
| `test_mcp_areas.py` | 39 | 10 passed, 1 failed, stopped (test premise, then a real bug: radius with a governorate was ignored, fixed) | 39 passed |
| `test_mcp_point.py` | 27 | 25 passed, 2 failed (2 test-wording errors) | 27 passed |
| `test_mcp_area_tools.py` | 30 | 30 passed | 30 passed |
| `test_mcp_schools.py` | 10 | 10 passed | 10 passed |
| `test_mcp_server.py` | 5 | 5 passed | 5 passed |
| existing tests | 110 | — | 110 passed (unchanged) |

**MCP Inspector:**
- v1.0.9 CLI crashed inside the Inspector package ("Cannot find module 'rxjs'").
- **v2.19.0 CLI:** `tools/list` returned 6 tools, and `tools/call` succeeded for 6 of 6 (`isError: false`, `ok: true`).
- Interactive web page: **not done**.

## 12. Problems met

| Problem | Effect | Resolution |
| --- | --- | --- |
| mcp 2.x renamed `FastMCP` to `MCPServer` | plan text outdated | read the package source first; used `MCPServer` |
| HDX (403) and PCBS (TLS error) not reachable automatically | PCBS locality polygons unverified | not used; documented as blocked |
| numpy boolean `is True` check | hidden duplicates could have appeared | fixed with `_true()` |
| Radius silently ignored for governorates | wrong silent behaviour | now `invalid_input` |
| Exact-boundary case: a user point exactly on a cell centre + WGS84 round trip (≈ 1 cm) | 75 instead of 81 cells | expected; school circles use the school's cell centre, so I2 is exact |
| PROJ conflict when rasterio is imported before `src` | EPSG:28191 unknown | `mcp_server/__init__.py` imports `src` first |
| 229 schools with Latin text in the Arabic-name field (source data) | English text shown as Arabic | `name_ar` left empty; original kept as alias |
| One MoE locality code without any name | build crash | status `no_name_in_source` |
| PLAN.md: A0 inserted 8.2 between 8.1 and its last lines | confusing roadmap | moved |
| Deprecations (`shapely.ops.transform`, `Affine *`, `ndarray.ptp`) | warnings | replaced |
| Inspector v1 crash | no Inspector check | v2 CLI used |
| Git Bash ignores `TZ=Asia/Hebron` | wrong clock in one command | times taken with Python `zoneinfo` |

## 13. Limitations

- **Science (unchanged, repeated in every answer):**
  - susceptibility ≠ a flood on a given day;
  - 9 km rain with no intensity, one model run;
  - no routing and no drainage;
  - S for dry soil;
  - not validated against observed floods;
  - 100 m cells;
  - schools are 2015 MoE points, Nablus only.
- **Place search:**
  - GeoNames name gaps (§8); 98 localities without a location;
  - no locality or neighbourhood boundaries (named points need a distance);
  - Arabic wording not yet reviewed by a native reader.
- **Tools:**
  - The class map for the whole West Bank is too large (numbers still work).
  - Map outlines are simplified by 20 m for display only.
  - The forecast is only as fresh as the runs on disk until Step 8.2 exists. Today (14 Dec) the default forecast answer is `no_forecast`, because the newest run is for 13 Dec.

## 14. Traceability updates (`docs/REQUIREMENTS_TRACEABILITY.md`)

| Status | Items |
| --- | --- |
| ✅ | M2c, M2e, M2g, R-C, G1, G2, G3, G10, G11; M2j for the 6 tools |
| ◐ partial | M2a, M2d, M2f (items 1, 3 and 4 done; 2 is Part B), M4, R-T (Part A done, 8.2 not), R-U (tools done, UI not), M3d / R-F / M7e (tool signals done; agent and acceptance tests not), M8-1 (half) |
| ☐ unchanged | M2b, M2h, M2i, M1a, M1b, M3a–c, M5, M6, M7a–d, M8-2..6, G4, G5, G7, G8, G9 |

## 15. Dependencies on Basmala

| What | Why | When |
| --- | --- | --- |
| Read the Arabic texts (`responses.py` limitations and disclaimer, `glossary.py`, tool messages) | they were written by Claude | before the UI (9.2) |
| Verify the PCBS locality layer (availability, licence, quality) or confirm it is not available | G5; would let localities be areas, not points | before Part B |
| Final screening-table columns (`runoff_status`, `window_local_date`, `coverage_250/500`) | Step 8.2 regenerates the table; Part A tools compute live and do not need it | before 8.2 |
| Catalogue (7.2), H7 / H8 | Part B tools `list_layers`, `describe_layer`, `pcbs_indicator`, `search_documents` | Part B |
| UI uses `docs/MCP_TOOLS.md` §2.8 | map roles, simple / technical panels, credits (GeoNames, Open-Meteo, OSM) | 9.2 |

Nothing in Basmala's files (`src/schools.py`, notebooks 12–15, her data) was changed.

## 16. Manual checks for Zaina

1. **Interactive Inspector (15 min):** run `npx @modelcontextprotocol/inspector@2 .venv\Scripts\python.exe -m mcp_server.server`. In the web page, run `search_places` with "نابلس" (expect 2 choices), then `point_query` with `{"name":"NBL-1145"}`, `rain_mode` = scenario and `scenario_mm` = 80 (expect Q 25.289).
2. **Names you know (15 min):** try 5–10 Arabic and English names (villages, schools) with `search_places`. Note any wrong first result.
3. **Arabic wording (with Basmala, 30 min):** see §15.
4. **QGIS (optional, 10 min):** count the cell centres in the square 173000–175000 × 180000–182000 (EPSG:28191). Expect 400.
5. **Git (10 min):** §17.
6. **Decide:** commit the two course PDFs in `docs/course/` (recommended, ≈ 0.4 MB) or keep them local.

## 17. Git status and staging commands

**Current status (branch `zaina`, nothing staged):**

| Group | Files |
| --- | --- |
| Modified by this work | `data/README.md`, `docs/DATA_SOURCES.md`, `docs/PLAN.md`, `docs/PROGRESS_REVIEW.md`, `docs/QGIS_VALIDATION.md` (3 dates), `requirements.txt`, `src/config.py` |
| Modified, **not** by this work | `tests/acceptance/qgis_reference.qgz`: only QGIS's save time changed (13 Dec 23:23 → 14 Dec 00:11); the project content is identical |
| New from this work | `mcp_server/`, `scripts/build_gazetteer.py`, `tests/test_mcp_*.py` (7), `docs/MCP_TOOLS.md`, `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`, `docs/MCP_PART_A_REVIEW.md`, `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/course/` (2 PDFs) |
| Untracked, older, not from this work | `Palestine_GIS_MCP_RAG_PCBS_Project_EN.pdf` and `Integrated_GIS_Planning_Questions_EN (1).pdf` (root copies of `docs/course/`); 2 files with broken names (captured Git output from 11 Dec: `3.1-4.1: pinned ECMWF IFS…` and `: finalize project decisions…`); `fhi_breaks_provisional.json`; `docs/figures/qgis_validation/03_R_voronoi.pgw` (QGIS world file of a committed figure) |
| Git-ignored data (do not commit) | `data/external/geonames/2026-12-13/`, `data/processed/gazetteer/` (rebuild with `scripts/build_gazetteer.py`; share the GeoNames folder with Basmala via the Drive) |

**Recommended commands** (yours to run; no attribution lines):

```powershell
git status
git diff --stat
git restore tests/acceptance/qgis_reference.qgz     # optional: only a timestamp changed
git add mcp_server scripts/build_gazetteer.py tests/test_mcp_data.py tests/test_mcp_search.py tests/test_mcp_areas.py tests/test_mcp_point.py tests/test_mcp_area_tools.py tests/test_mcp_schools.py tests/test_mcp_server.py
git add src/config.py requirements.txt data/README.md
git add docs/MCP_TOOLS.md docs/MCP_PART_A_IMPLEMENTATION_LOG.md docs/MCP_PART_A_REVIEW.md docs/REQUIREMENTS_TRACEABILITY.md docs/PLAN.md docs/PROGRESS_REVIEW.md docs/QGIS_VALIDATION.md docs/DATA_SOURCES.md
git add docs/course                                  # if you decide to commit the briefs
git status                                           # check: no data/, no __pycache__, no root PDFs
git commit -m "Step 8.1 Part A: MCP server with 6 tools (search_places, resolve_study_area, point_query, runoff_scenario, area_by_class, schools_near), local gazetteer, 193 tests, docs"
git push origin zaina
```

- After pushing, open a PR `zaina` → `main` as usual.
- The two broken-name files can be deleted.
- Decide yourself about `fhi_breaks_provisional.json` and the `.pgw` file. The `.pgw` is harmless; commit it next to its `.png` only if you want the figure georeferenced.

## 18. Progress and remaining effort

- Plan: **≈ 52 of ≈ 126 planned hours (≈ 41 %)**. On 14 Dec the plan grew by 10 h: 8.1 went from 16 to 22 h, and 8.2 (4 h) was added.
- Part A was planned at ≈ 13 h. The automated build took ≈ 41 min, plus about 1–2 h of your review and manual checks.
- Remaining before 20 Dec (from `docs/PLAN.md`):

  | Owner | Items |
  | --- | --- |
  | Zaina | Part B ≈ 9 h; 8.2 ≈ 4 h; agent 9.1 ≈ 7 h; acceptance tests; setup guide; slides |
  | Basmala | 5.2 maps; PCBS 6.1; RAG / catalogue 7.x; UI 9.2; shared tests |

- Your 49 h until Thursday 17 Dec cover Part B, 8.2 and the agent with margin, if Basmala's H7 / H8 / catalogue arrive in time for Part B.

## 19. Readiness for Step 8.2 and Part B

**Step 8.2 (automatic refresh): ready to start.** What exists:

- **Pointer contract:** `data/processed/forecast_latest.json` with `run_id`, `window_local_date`, `rain_raster`, `runoff_raster` (absolute paths, or paths relative to the pointer's folder) and optionally `init_utc`.
  - The server re-reads it on every call.
  - It rejects a pointer that is incomplete, names missing files, or has a date that contradicts the raster metadata.
  - In those cases it falls back to discovery, with a warning.
- **Discovery** of complete runs (R + Q + metadata with a local day); pre-T11 runs ignored.
- **Freshness at call time** (Asia/Hebron); tomorrow-only by default; ARCHIVED labelling on request.
- **Cache keyed by file modification time:** a rewritten run is reloaded without restarting the server, and the old copy is dropped.
- **Live school indicators:** the tools compute them from the current R / Q rasters with the Step 5.1 functions, so a new run updates every school answer automatically.

`refresh()` still has to:

1. fetch and build tomorrow's run;
2. write R / Q and the metadata;
3. regenerate the screening table;
4. write the pointer **atomically** (temporary file, then rename);
5. keep the old pointer if anything fails;
6. lock against overlapping runs.

Tests for "API down → old pointer kept" belong to 8.2.

**Part B: ready, with dependencies.** Ready now:
- the shared modules (`responses`, `areas`, `layers`, `cell_report`, `place_record`);
- `school_profile` can reuse `point_query.cell_report`;
- `schools_in_area` can reuse `areas.resolve` with the school points.

Part B still needs Basmala's catalogue, PCBS tables and RAG index.

## 20. Simple explanation for the supervisor

We built the "engine room" of the assistant: a small server that answers six kinds of questions with exact, checked numbers. The chat assistant of the next step will call it.

1. **Find a place** by name, in Arabic or English, even with different spellings. If two places share a name, it asks which one is meant.
2. **Check an area:** a governorate, a distance around a village or school, or a shape drawn on the map.
3. **Describe one place:** how susceptible it is to flooding in general (five classes from Dr. Shadeed's index), and, separately, whether rain forecast for tomorrow would produce runoff there.
4. **Summarise runoff over an area:** for tomorrow, or for a "what if 80 mm falls?" scenario.
5. **Measure how much of an area is in each susceptibility class**, also near schools.
6. **List the schools near a place**, each with its class and runoff status.

How the server behaves:

- Every number comes from the same validated code we already checked against QGIS, and the server reproduces those QGIS results exactly.
- It never mixes susceptibility and forecast runoff into one score, and never calls a place "safe".
- It never guesses a distance or a place.
- It never shows an old forecast as tomorrow's.
- Every answer has a short version for non-experts, a technical version, the data sources and the limitations, in English and Arabic.
