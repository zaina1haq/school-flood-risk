# MCP Part A — implementation log

**Purpose:** a step-by-step record of how MCP Part A (Step 8.1 A) was built, so that Zaina can review, understand and defend every part of it. It is also the **checkpoint** file: if work stops, the next session starts from the "Checkpoint" section.

**Approval:** Zaina approved the revised plan and authorised independent work on A0–A7 on 2026-12-14 (Asia/Hebron), with these limits: no Git staging/commit/push/merge; no LLM, agent, RAG, UI, Part B or full Step 8.2; no change to scientific methods; no invented data; no online geocoder; stop at the end of Part A.

All times are Asia/Hebron local time (UTC+2 in December).

---

## Checkpoint (always up to date)

| Item | State |
| --- | --- |
| Last completed step | A7 — **Part A finished** |
| Step in progress | none (stopped at the end of Part A, as instructed) |
| Test result at last checkpoint | **303 passed** (baseline 110 + 24 A1 + 58 A2 + 39 A3 + 27 A4 + 30 A5 + 10 A6 + 5 A7) |
| Exact next action | Zaina: read `docs/MCP_PART_A_REVIEW.md`, do the manual checks (§16), commit (§17). Next phase (Part B / 8.2) only after her approval. |
| Git | nothing staged or committed by Claude (Git restriction) |

---

## Baseline (2026-12-14 00:58)

- Branch `zaina` = `origin/zaina`; files identical to `origin/main` (PR #8 merged; `zaina` is 2 merge commits behind `main`, no file differences). `origin/basmala` = `9574c21` (11 Dec), nothing new.
- `pytest`: **110 passed**.
- Working tree before any change: `tests/acceptance/qgis_reference.qgz` shows as **modified** (not by Claude; QGIS rewrites the project file when it is opened and saved again after the commit). Untracked: 2 stray root files with broken names, the 2 course PDFs in the root, `fhi_breaks_provisional.json` (root), `docs/figures/qgis_validation/03_R_voronoi.pgw`. None of these were touched.

---

## A0 — Setup, documentation corrections, traceability, roadmap, dependency

**Status:** ✅ done · **Start:** 2026-12-14 00:58 · **End:** 2026-12-14 01:01

**Objective:** prepare the repository for Part A without changing any scientific content.

### What was done

1. **Date corrections.** On 13 Dec evening Claude wrote "14 Dec" into the QGIS validation documents, although the work happened on 13 Dec. Checked first (as Zaina asked): the QGIS project was saved at `2026-12-13T21:23:16Z` = **13 Dec 23:23** Asia/Hebron, the commit `db351f3` at `21:32:35Z` = **13 Dec 23:32**; the clock at the time of the wrong entries was 13 Dec ≈ 23:40. Corrected **8** places (2 more than listed in the plan, found by a full search):
   - `docs/QGIS_VALIDATION.md`: "Review of 13 Dec", "confirmed in Python on 13 Dec", "(Step 5.1), done 13 Dec".
   - `docs/PROGRESS_REVIEW.md`: "Last updated 2026-12-13", "review 2026-12-13", "Progress (13 Dec)", "On 13 Dec `origin/basmala`…", "**Yes** (13 Dec)".
   - A final search finds no "14 Dec" / "2026-12-14" left in these two files.
2. **Dependency installed:** `mcp` (the official Model Context Protocol Python SDK), command `.venv\Scripts\python -m pip install mcp`.
   - Installed version **mcp 2.3.0** (+ `mcp-types 2.3.0`). New indirect packages: annotated-types 0.8.0, cryptography 51.0.1, httpcore2 2.18.1, httpx2 2.18.1, opentelemetry-api 1.46.1, pydantic 2.14.4, pydantic_core 2.50.5, PyJWT 2.15.1, python-multipart 0.0.34, pywin32 312, sse-starlette 3.8.0, starlette 1.10.0, truststore 0.10.5, typing-inspection 0.4.5, uvicorn 0.56.0.
   - `requirements.txt` was checked to be identical to the environment before the install (only line endings differed) and was replaced by the new `pip freeze` (17 lines added, nothing removed or changed).
   - **Unexpected finding:** mcp 2.x is a new major version. `FastMCP` (the name in the 1.x documentation and in our plan) was **renamed `MCPServer`** (`from mcp.server.mcpserver import MCPServer`). The package source was read before writing any server code: `@server.tool()` registers a function, `server.run("stdio")` starts it, `mcp.Client(...)` connects to a server object in-process or to a subprocess (`StdioServerParameters`).
3. **Course briefs filed:** copied (not moved) the two root PDFs to `docs/course/Palestine_GIS_MCP_RAG_PCBS_Project_EN.pdf` and `docs/course/Integrated_GIS_Planning_Questions_EN.pdf`. The originals in the root are untouched. The text was compared with the `.docx` originals in Zaina's Downloads folder (same content; the two `Integrated…docx` files are byte-identical).
4. **Requirements traceability matrix:** new `docs/REQUIREMENTS_TRACEABILITY.md` (mandatory / required-in-practice / illustrative / optional; status, owner, stage, component, acceptance evidence; gaps G1–G11 with the decisions of 14 Dec).
5. **Roadmap:** `docs/PLAN.md` Phase 8 now records the 14 Dec revision (12 tools, Part A / Part B, scenario input rule, Step 8.2 automatic forecast refresh).

### Files

- Created: `docs/REQUIREMENTS_TRACEABILITY.md`, `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`, `docs/course/` (2 PDFs).
- Modified: `docs/QGIS_VALIDATION.md` (3 dates), `docs/PROGRESS_REVIEW.md` (5 dates), `docs/PLAN.md` (Phase 8), `requirements.txt` (+17 pinned packages).

### Tests

- `pytest` after A0: **110 passed** (= baseline). No code changed.

---

## A1 — Package skeleton, result format, glossary, data access, forecast selection

**Status:** ✅ done · **Start:** 2026-12-14 01:01 · **End:** 2026-12-14 01:09

**Objective:** one shared foundation for all 6 tools: a single response format (simple + technical view, bilingual), a glossary so users never need jargon, cached data loading, and a strict forecast-selection rule (tomorrow only; archived only on explicit request).

### Files

- Created: `mcp_server/__init__.py`, `mcp_server/tools/__init__.py` (docstrings only), `mcp_server/responses.py`, `mcp_server/glossary.py`, `mcp_server/data.py`, `tests/test_mcp_data.py`.
- Modified: `src/config.py` (4 new paths only: `RUNOFF_OUT`, `FORECAST_POINTER`, `GEONAMES_SNAPSHOT_DIR`, `GAZETTEER_PATH`; nothing existing changed).

### What each new module does

| Module | Main contents | Reuses |
| --- | --- | --- |
| `responses.py` | `ok()` / `error()` build every tool answer: `ok, tool, schema_version, query, simple, technical, units, fields, warnings, limitations, disclaimer, sources, crs, geometry`. 10 error codes (`ERROR_CODES`), 14 bilingual limitations (`LIMITATIONS`), the disclaimer (not an official warning; no guarantee of safety), `SOURCES`, `clean()` (numpy → plain JSON, NaN → null). Unknown codes / limitation keys raise an error, so a tool cannot invent one. | — |
| `glossary.py` | `TERMS`: 21 terms (FHI, class, S, Ia, R, Q, runoff_status, coverage, areas, distance, freshness, scenario, named point…) with English and Arabic names and plain explanations; `describe(fields)` returns only known terms (unknown ones are skipped, never invented). | — |
| `data.py` | cached `static_grids()` (S, FHI, FHI class), `governorates()`, `schools()`; `ForecastRun`; `discover_runs()`; `read_pointer()`; `select_forecast()`; `run_grids()` (cache keyed by run id + file modification times); `scenario_grids()`; `rain_context()` (one rain input for every tool); `clear_caches()`. | `src.grid.read_raster/assert_on_master_grid`, `src.fhi.classify_fhi`, `src.rain.forecast_freshness`, `src.runoff.run_uniform/uniform_rain` |

**Data flow (forecast):** request → `rain_context()` → `select_forecast()` → pointer file (if valid) + runs discovered from metadata → freshness at call time (Asia/Hebron) → chosen run → `run_grids()` (cached) → R, Q arrays used by the tool.

### Decisions (with reasons)

1. **Runs without `window_local_date` are ignored** (the 11 Dec "next 24 h" run `…_from2026121115_24h`, run id `…T1405Z`). Reason: decision T11 defines the forecast as tomorrow's local day; the old window does not match it. Alternative (keep it, labelled) rejected: it would be a different quantity.
2. **Default request = tomorrow only.** If there is no run for tomorrow the tool returns `no_forecast` and *describes* the latest run (date + "ARCHIVED" label) instead of using it. An archived run is used only when the caller names its date or run id; the answer then carries the warning `forecast_archived` and the limitation `archived_forecast`. Reason: approved rule "never present an archived forecast for a different date as tomorrow's".
3. **Pointer first, discovery second.** The pointer (`data/processed/forecast_latest.json`, to be written by Step 8.2) is re-read on every call. An invalid pointer is not used; discovery is used and the warning `forecast_pointer_invalid` is added. A pointer whose date contradicts the raster metadata is rejected. Reason: prepares 8.2 without implementing it.
4. **Cache key = (run id, modification times of R and Q).** A rewritten file gives a new key, so new data is loaded and the old copy is dropped (max 4 runs in memory). Reason: cache invalidation for automatic refresh.
5. **FHI class is computed with the validated `classify_fhi`** from the FHI raster (not a new rule); the test proves it is identical to `wb_fhi_class.tif`.
6. **Scenario range 0–500 mm** is an input check only (approved 14 Dec), not a hazard threshold. Forecast and scenario inputs cannot be mixed (`invalid_input`).

### Tests

- Command: `.venv\Scripts\python -m pytest tests/test_mcp_data.py -q` → **24 passed**.
- Full suite: `.venv\Scripts\python -m pytest -q` → **134 passed** (110 baseline + 24 new), 0 failed, 0 skipped.
- Covered (expected = observed): envelope keys and JSON safety; unknown error code / limitation rejected; NaN → null; glossary and limitations bilingual; FHI class counts 43,425 / 84,800 / 158,312 / 205,640 / 69,849 (= QGIS §2) and equality with `wb_fhi_class.tif`; 17 governorates, 323 schools in EPSG:28191; discovery finds the 12 and 13 Dec runs and not the pre-T11 run; "tomorrow" on 11 Dec → 12 Dec run, on 12 Dec → 13 Dec run; on 13 Dec (13 Dec run = today) and 14 Dec → `no_forecast` with the 13 Dec run described as ARCHIVED; explicit `forecast_date=2026-12-12` → archived run with warning; unknown run id → `no_forecast`; valid pointer preferred; incomplete pointer → warning + discovery; pointer with a contradicting date rejected; cache reload after a file timestamp change (on **copies** in a temporary folder, the validated files were not touched); scenario 80 mm mean Q = **5.343** (= QGIS §6); 7 invalid rain inputs rejected.

### Problems

- Git Bash ignores `TZ=Asia/Hebron` (printed 23:08 of 13 Dec). Times in this log are taken with Python `zoneinfo` instead.

### Limitations / manual checks for Zaina

- The Arabic wording in `glossary.py` and `responses.py` was written by Claude; Basmala or Zaina should read it once for naturalness.

---

## A2 — Geographic search: gazetteer + `search_places`

**Status:** ✅ done · **Start:** 2026-12-14 01:09 · **End:** 2026-12-14 01:15

**Objective:** let users name places in Arabic or English (governorates, cities, towns, villages, localities, schools) and get a certain answer, a short list to choose from, or an honest "not found". Local data only: no online geocoder.

### Files

- Created: `mcp_server/gazetteer.py`, `mcp_server/tools/search_places.py`, `scripts/build_gazetteer.py`, `tests/test_mcp_search.py`.
- Data added (git-ignored, under `data/`): `data/external/geonames/2026-12-13/PS_main.zip`, `PS_alternateNames.zip`, `manifest.json` (URLs, SHA-256, dates, licence); `data/processed/gazetteer/gazetteer.csv` and `gazetteer.json` (the build report).

### Data sources, licences and dates

| Source | Used for | Licence | Date |
| --- | --- | --- | --- |
| COD-AB ADM2 (`pse_admin2.shp`) | 17 governorate polygons | HDX, public | v1, valid from 2023-10-19 |
| MoE schools 2015 (`schools_WB.shp`) | 2,359 school points; 422 locality names with PCBS codes (fields `locname`, `locid`) | HDX, public | 2015 |
| GeoNames PS | 1,272 populated places (feature class P) with Arabic/English alternate names | CC BY 4.0 | files dated 2026-12-13 04:48/04:56 UTC; downloaded 2026-12-14 00:44 |
| PCBS locality polygons | **not used**: availability and reuse terms could not be verified (automated access failed with a TLS error; HDX communities dataset returned 403) | — | — |

SHA-256 of the GeoNames files: `PS_main.zip` c54de204…e2fe, `PS_alternateNames.zip` 7f467183…e3fb (full values in `manifest.json`).

### How it works

1. `scripts/build_gazetteer.py` (run once, ~3 s) reads the four sources and writes one table with a stable `place_id` per place: `gov:<pcode>`, `loc:<PCBS code>`, `sch:<MoE schid>`, `gn:<geonameid>`. Each row has: kind, geometry type (`polygon` / `named_point` / `unlocated`), Arabic and English names, aliases, source, source id, source date, PCBS code, governorate (point-in-polygon with COD-AB), WGS84 and Palestine Grid coordinates, `in_study_area` (the point falls in a valid cell of the master grid), `in_nablus_governorate` (school-layer coverage), GeoNames feature code, link status, notes.
2. `mcp_server/gazetteer.py` normalises names (Arabic hamza/madda/tashkeel/tatweel, ة→ه, ى→ي, Latin accents, apostrophes, the article ال / al- / el-, MoE abbreviations like "sec.") and matches in tiers: **exact → variant (consonant skeleton of a Latin spelling) → prefix → whole word → fuzzy (difflib ≥ 0.80)**.
3. **Only an exact match can resolve a place**, and only if it is the only one. Several exact matches → `ambiguous` (the user chooses; governorate first, then locality, school, GeoNames place, settlements last). Only non-exact matches → `needs_confirmation`. Mode `autocomplete` returns prefix suggestions.
4. `search_places` validates inputs, applies an optional governorate filter (which must itself be an exact governorate name), and returns the standard result format with a GeoJSON point layer (EPSG:4326) of the places that have a location.

### Decisions (with reasons)

1. **Locality coordinates only from a verified GeoNames match.** A MoE locality gets the point of a GeoNames populated place only if (a) the normalised Arabic names are equal and (b) that place lies within **3,000 m** of a school of the same locality, and (c) exactly one GeoNames place passes and it is not claimed by another locality. Otherwise the locality stays **"unlocated"** (no coordinates) and says why. The 3,000 m tolerance is a matching-quality check, not a hazard threshold. Alternatives rejected: the average of the locality's schools (that would be an invented locality location); name-only matching (would join villages with the same name in other governorates).
2. **GeoNames is not altered.** All 1,272 class-P features are kept with their original feature codes (PPL 823, PPLX 208, STLMT 193, …). Filtering is explicit (class P only). A GeoNames place that was linked to a MoE locality stays in the file with `hidden=True`, so the same village is not shown twice. Israeli settlements (STLMT) are kept and ranked after other places (approved default: prioritise Palestinian localities and schools).
3. **Governorate Arabic names added by hand** (COD-AB v1 has an empty Arabic field): 16 standard names + اللطرون for Latrun, plus common English spellings. Recorded in the script.
4. **Gaza places are included but flagged** `in_study_area = false`, so a user gets "outside the study area" instead of "unknown place".
5. **PCBS codes are copied as they are** from the MoE list (e.g. `10605` for Jaba', Jenin, which looks like a 6-digit code without its leading 0). They are not padded or changed.

### Measured coverage (build report `gazetteer.json`)

| Item | Count |
| --- | --- |
| Rows | 4,070 (2,359 schools, 1,272 GeoNames places, 422 localities, 17 governorates) |
| Schools in the study area (valid cell) | 2,351 of 2,359 |
| Schools without a PCBS locality code in the MoE list | 247 (230 of them in the Nablus directorate) |
| Schools of the primary layer found (by `source_id`) | 323 of 323 |
| GeoNames P places in the study area | 1,135; with an Arabic name: 885 of 1,272 |
| Localities linked to a verified location (14 Dec; **superseded 15 Dec by F08**: 416 of 422 located, 92 of them by a point inside the PCBS polygon; Nablus 26 of 26; see `docs/STAGE5_VALIDATION_2026-12-16.md` §2) | **324 of 422 (77 %)**; 83 no Arabic name match, 9 no name in the MoE list, 4 ambiguous link, 2 name match too far |
| Nablus Governorate localities (code 15…) | **23 of 26 linked**; not linked: بيتا (GeoNames has no Arabic name for Beita), حوارة (two GeoNames records within 3 km → ambiguous), one more without a name match |

### Tests

- `pytest tests/test_mcp_search.py -q` → **57 passed** (first run: 56 passed, 1 failed — see Problems).
- Full suite: **191 passed** (134 + 57), 0 failed, 0 skipped.
- Covered: 17 spelling-equivalence cases (Arabic hamza/ta marbuta/tashkeel/tatweel/digits, Latin accents/apostrophes/articles); different names stay different; skeleton only for Latin; exact → resolved; same name → ambiguous (Nablus governorate vs city; جبع in Jenin and Jerusalem); governorate filter resolves it; misspellings (Naplus, Beit Furiq) and partial names (Furik) are never auto-accepted; autocomplete; unknown place; hidden duplicates; 11 invalid inputs; missing gazetteer → `data_unavailable`; gazetteer counts; nothing invented for unlocated localities; linked places hidden and cross-referenced; STLMT preserved (193); Gaza outside coverage; NBL-1145 in cell (365, 356) = QGIS §5.1; Arabic/English/variant spellings of Beit Furik and Sebastia; sources with the snapshot date; GeoJSON lon/lat order; speed (< 2 s for 4 searches; observed about 0.01 s each).

### Problems

- The hidden-place check used `is True`, which fails for numpy booleans (found by the hand-made gazetteer test). Fixed in `gazetteer.py` with a `_true()` helper; the test was not changed.
- One MoE locality code had no name in any of its schools: the build first crashed; now it gets the status `no_name_in_source`.

### Limitations / manual checks for Zaina

- English "Beita" resolves to the GeoNames place "Baytā at Taḩtā" (one part of Beita), because GeoNames lists "Beita" as an alternate name of that record; Arabic "بيتا" resolves to the MoE locality, which has no verified location. This is a source-data gap, documented, not hidden.
- Nablus city has no MoE locality code (its schools have no `locid`), so "نابلس" returns the governorate and the GeoNames city point.
- Please try 5–10 names you know (Arabic and English) with `search_places` once the server runs (A7) and note anything surprising.

---

## A3 — Study areas: `areas.py` + `resolve_study_area`

**Status:** ✅ done · **Start:** 2026-12-14 01:15 · **End:** 2026-12-14 01:19

**Objective:** one checked way to say "where": governorate, place name or place id with a distance, point with a distance, drawn polygon, or the whole study area. Every area tool uses the same code, so areas are counted the same way everywhere.

### Files

- Created: `mcp_server/areas.py`, `mcp_server/tools/study_area.py`, `tests/test_mcp_areas.py`.

### Functions

| Function | Purpose |
| --- | --- |
| `resolve(desc)` | area descriptor → `Area` (mask of cells, outline, label, place, notes) or `AreaError(code, en, ar, candidates, details)` |
| `circle_mask(x, y, r)` | cells whose centre is within r (exact distance), clipped to the grid |
| `governorate_area(pcode)` | COD-AB polygon → cells by `src.grid.polygon_mask` (cell-centre rule, reused) |
| `coverage(area)` | cells, valid cells (S and FHI both valid), share, A4 status, areas (cells / geometry), governorates touched with shares, Latrun separately |
| `require_coverage(area, cov)` | no valid cell → `outside_coverage`; area smaller than a cell → `invalid_input`; some invalid cells → warning `partial_coverage` |
| `display_geometry(area)` | outline in EPSG:4326 for the map (simplified by 20 m, **display only**) |
| `resolve_study_area(area)` (tool) | the above + the standard result format; returns `area_normalized` for reuse by other tools |

Reused: `src.grid.polygon_mask`, `cell_of`, `cell_center`; `src.schools.window_offsets` (in tests); `mcp_server.data.static_grids/governorates`; `search_places`.

### Decisions (with reasons)

1. **Circles use the exact distance from cell centres**, not a buffer polygon. Reason: the polygon method loses the 12 cells lying exactly on a 500 m circle (73 instead of 81; QGIS §5.1 note).
2. **Around a school the centre is the school's cell centre** (as I2, A3), so 250 / 500 m around a school = the 21 / 81 cells of I2. Around a user point or a GeoNames place the point itself is the centre.
3. **No radius is ever assumed.** A named point or a point without `radius_m` → `needs_radius` (bilingual question). A radius given with a governorate, polygon or the study area → `invalid_input` (it is not silently ignored).
4. **Radius limit 20,000 m and polygon limit 10,000 vertices** are input checks only (not hazard values).
5. **Coverage = cells where both S and FHI are valid.** Whole study area = 561,860 cells (S valid 563,470; FHI valid 562,026; both 561,860).
6. **Ambiguous or uncertain names are never chosen**: `ambiguous_place` with the candidate list (also when the only matches are spelling variants: `details.resolution = needs_confirmation`). An MoE locality without a verified location → `data_unavailable` with its PCBS code.
7. **Latrun No Man's Land** is reported separately (`latrun_no_mans_land`) and not listed as a governorate (T9: loops over governorates skip `XJL`).
8. Invalid polygons (self-crossing) are **rejected, not repaired**, so the user's shape is never changed silently.

### Tests

- `pytest tests/test_mcp_areas.py -q` → **39 passed** (after 2 fixes, see Problems).
- Full suite: **230 passed** (191 + 39), 0 failed, 0 skipped.
- Spatial checks against QGIS (expected = observed): Nablus Governorate **60,507 cells**, all valid; geometry 605.017 km² (rounds to 605.0, QGIS §7); the 21 / 81-cell circles around NBL-1145 are exactly the I2 windows (same cells, not only the same count); 2 km × 2 km polygon in EPSG:28191 = 400 cells.
- Other cases: Arabic name and pcode give the same Hebron area; WGS84 and Palestine Grid input agree; needs_radius (3 cases); ambiguous Nablus → 2 candidates; "Naplus" not accepted; unknown place / unknown id / unlocated locality; Gaza and Paris → `outside_coverage`; 16 invalid descriptors; 6 invalid polygons (bow-tie, point, broken coordinates, empty collection, metres given as degrees, Gaza); > 10,000 vertices → `too_large`; partial coverage at the western data edge → warning; a box across the Nablus/Salfit border lists both, shares add up to 100 %; result structure, units, sources.

### Problems

- A new test placed a point exactly on a cell centre and compared WGS84 and Palestine Grid input. The coordinate round trip moves the point by about **1 cm**, and 12 cells lie exactly on the 500 m circle, so the WGS84 version found 75 cells instead of 81. This is a property of exact-boundary cases, not a code bug; the test now uses an off-centre point (counts equal). Recorded so that nobody expects user coordinates on a cell centre to reproduce I2 exactly; school-centred circles do (decision 2).
- The test for "radius with a governorate" showed the radius was **silently ignored** → fixed in `areas.resolve` (now `invalid_input`).
- `shapely.ops.transform` is deprecated in the installed shapely; replaced by `shapely.transform`.

### Manual checks for Zaina (optional)

- In QGIS, draw the 2 km × 2 km square (173000–175000, 180000–182000) and count cell centres: expect 400.

---

## A4 — `point_query`

**Status:** ✅ done · **Start:** 2026-12-14 01:19 · **End:** 2026-12-14 01:23

**Objective:** answer "what do the data say here?" for a point, a school or a named place: the static flood susceptibility (FHI class) and the modelled runoff of tomorrow's forecast or of a scenario, side by side, with the I2 neighbourhood and the T13 runoff status.

### Files

- Created: `mcp_server/tools/point_query.py`, `tests/test_mcp_point.py`.
- Modified: `scripts/build_gazetteer.py` (school names, see decision 4); gazetteer rebuilt.

### Functions

| Function | Purpose |
| --- | --- |
| `resolve_location(loc)` | lat/lon, x/y, place_id or name → point; governorate → `invalid_input` (area, not point); unlocated locality → `data_unavailable`; ambiguous/uncertain name → `ambiguous_place` |
| `cell_report(rows, cols, ctx)` | I1 + I2 (250/500 m) + runoff status for one or many cells — **reuses** `src.schools.i1_values`, `neighbourhood_stats`, `src.screening.runoff_status` (the validated Step 5.1 / T13 code). Also used for groups of schools (A6). |
| `governorate_of_cell`, `status_sentence` | plain bilingual context |
| `point_query(location, rain_mode, scenario_mm, forecast_date, run_id)` (tool) | the above + standard result; GeoJSON with the query point and the outline of its 100 m cell |

### Decisions (with reasons)

1. **The I2 window is centred on the cell of the point**, exactly as for schools (A3), so a school queried by point gives the same numbers as the screening table.
2. **The T13 status is applied to any point** with the same rules (Q > 0 is the only boundary). The wording says "computed here / nearby / not computed within 500 m"; "no modelled runoff" always carries "does NOT guarantee safety".
3. **NoData is never 0:** a cell where both S and FHI are NoData → `no_data`; one layer missing → values `null` + warning `partial_nodata`.
4. **School names:** 229 MoE schools have Latin text in the Arabic-name field of the source (e.g. NBL-1145 "ibn elhayatham basic for boys"; the primary layer copied it). The gazetteer now leaves `name_ar` empty for them and keeps the original text as an alias, with a note. No Arabic name was invented.

### Tests

- `pytest tests/test_mcp_point.py -q` → **27 passed** (first run 25 passed, 2 failed — test wording, see Problems).
- Full suite: **257 passed** (230 + 27), 0 failed, 0 skipped.
- QGIS / Step 5.1 references (expected = observed): NBL-1145 cell (365, 356), centre (174211.0, 180788.375), FHI 6.99 class 5, S 90, Ia 18, R 0.9 mm (12 Dec), Q 0 → `no_modelled_runoff`; at 80 mm Q **25.289** → `runoff_at_school`; NBL-1024 / 1257 / 1001 FHI, class, S, R as in the hand check; **all 323 schools** of `school_screening_nablus_TEST_uniform80.csv` and `…_for20261212.csv` reproduced (FHI, class, S, R, Q, Q_mean_500, pct_runoff_250, status_500).
- Other cases: lat/lon of a school → same cell; no field named like a score, risk, probability or safety class; no forecast for tomorrow (14 Dec) → `no_forecast` with the latest run described; archived 12 Dec only on request, labelled ARCHIVED with warning + limitation; scenario results carry no forecast limitations; 10 location errors (Paris, Gaza, ambiguous, misspelt, unknown, governorate, unlocated, bad numbers, empty, wrong type); NoData cell → `no_data`; 4 rain input errors; geometry (cell ≈ 100 m), units, sources, bilingual field descriptions.

### Problems

- Two new tests were wrong, not the code: one searched the whole text for "combined" (it appears in the sentence "never combined"), now it checks field names; one used `ndarray.ptp`, removed in NumPy 2 (now `np.ptp`).

---

## A5 — `runoff_scenario`, `area_by_class`, G1 (distance from schools), G2 (map geometry)

**Status:** ✅ done · **Start:** 2026-12-14 01:23 · **End:** 2026-12-14 01:26

**Objective:** area answers: "how much of this area produces runoff tomorrow / with 80 mm?" and "how much of this area is in each susceptibility class?", optionally split into the part within / beyond X m of schools (G1), with map polygons (G2) under a size limit.

### Files

- Created: `mcp_server/layers.py`, `mcp_server/tools/area_tools.py` (both tools), `tests/test_mcp_area_tools.py`.
- Modified: `mcp_server/__init__.py` (imports `src` first: PROJ fix, see Problems); `mcp_server/areas.py` (study area = cells where S **or** FHI has data, see decision 5); `tests/test_mcp_areas.py` (the study-area expectation of A3 updated accordingly: 563,636 cells, 561,860 with both layers, warning `partial_coverage`).

### Functions

| Function | Purpose | Reuses |
| --- | --- | --- |
| `layers.school_distance_mask(d)` | G1: union of cells whose centre is within d m of any school's cell centre (cached per d) | `src.schools.window_offsets` (I2 rule) |
| `layers.cell_polygons(codes, mask)` | G2: dissolve cells with the same code into polygons (exact cell edges), EPSG:4326, size limit | `rasterio.features.shapes`, `src.grid.master_profile` |
| `runoff_scenario(area, rain_mode, scenario_mm, forecast_date, run_id, school_distance_m, include_runoff_cells)` | runoff summary over the area (+ within/beyond schools, + runoff-cell polygons) | `src.runoff.runoff_summary`, `data.rain_context`, `areas` |
| `area_by_class(area, school_distance_m, include_geometry)` | FHI class table (cells, km², dunums, % of valid area) (+ within/beyond, + class polygons) | `data.static_grids` (`classify_fhi`) |

### Decisions (with reasons)

1. **G1 union, cell-centre rule, school cell centre:** a cell is "within d m of a school" when its centre is within d m of the centre of ANY school's cell (exactly the I2 rule). Overlapping circles are counted once (union). Proven equal to an independent method (exact circles around each of the 323 schools).
2. **`school_distance_m` must be given; limit 5,000 m** (input check only). No default distance.
3. **Schools = primary layer (323, Nablus only).** For an area that reaches outside Nablus Governorate the tool warns `schools_outside_nablus_not_in_layer` and adds the limitation `schools_2015_nablus`: "beyond" there does not mean "far from schools".
4. **G2 size limit 50,000 vertices.** Nablus classes need ≈ 24,500 (≈ 0.9 MB of JSON); the whole West Bank ≈ 222,000 → `too_large` with a suggestion. Geometry is optional (`include_geometry`, `include_runoff_cells`, default false), so the numbers always work.
5. **Study area = cells where S or FHI has data (563,636); each tool counts the cells valid for its own layer.** Reason: with "both valid" (561,860) the class areas of the West Bank would not match the validated FHI counts (FHI has 166 cells where S is NoData). Coverage still uses "both valid" and reports 99.7 %.
6. **No combination:** `area_by_class` has no runoff field; `runoff_scenario` has no class field. The only runoff boundary is Q > 0. A zero-runoff answer says it "does not guarantee that no flooding can happen".

### Tests

- `pytest tests/test_mcp_area_tools.py -q` → **30 passed** (first run, no failure).
- Full suite: **287 passed** (257 + 30), 0 failed, 0 skipped.
- QGIS references (expected = observed): Nablus 60,507 valid cells; mean Q 0.85 / **6.566** / 13.10 mm at 50 / 80 / 100 mm; archived 12 Dec R max 2.7, mean 1.174 mm; FHI class cells Nablus 0 / 1,505 / 14,380 / 34,777 / 9,845 and West Bank 43,425 / 84,800 / 158,312 / 205,640 / 69,849; volume = mean Q × cells × 10 m³.
- G1: union mask = independent exact-circle method at 250 and 500 m; union smaller than 323 × 21 / 323 × 81 (overlaps counted once); within + beyond = whole (classes and runoff cells; volume within ±1 m³ rounding); single school: 250 m area with 250 m distance → 21 within, 0 beyond; 500 m area → within + beyond = 81; Hebron → 0 within + warning; 6 invalid distances (0, negative, 5,001, text, true, infinite) for both tools.
- G2: class polygons of a 2 km area cover exactly the counted cells (area per class = cells × 10,000 m²); whole West Bank → `too_large`; Nablus → > 100 polygons; runoff-cell polygons appear only where Q > 0 (none at 10 mm).
- Other: no forecast for tomorrow → `no_forecast`; zero runoff wording; 4 area errors for both tools; non-boolean flags; structure, units, sources, limitations.

### Problems

- **PROJ conflict (environment):** importing `rasterio` before `src` picked up the PostGIS `proj.db` (`PROJ_LIB` points to PostgreSQL 17), and EPSG:28191 failed. The project already fixes this in `src/__init__.py` (Step 1.1) but only if `src` is imported first. `mcp_server/__init__.py` now imports `src` first, so the server is safe whatever the import order. Nothing on the computer was changed.
- rasterio warned that `Affine * Affine` is deprecated → `@` used.

---

## A6 — `schools_near` (I1/I2 for a group of schools)

**Status:** ✅ done · **Start:** 2026-12-14 01:26 · **End:** 2026-12-14 01:28

**Objective:** "which schools are within X m of here, and what do the data say for each?" — nearest first, each with its FHI class and (if a rain source is chosen) its runoff, I2 and T13 status, plus counts for the group.

### Files

- Created: `mcp_server/tools/schools_near.py`, `tests/test_mcp_schools.py`.

### How it works

`resolve_location` (A4) → explicit `radius_m` (`check_radius`, A3) → straight-line distance from the query point to each school point of the primary layer (EPSG:28191) → schools with distance ≤ radius, nearest first → `cell_report` (A4, = Step 5.1 functions) for their cells → group counts (`by_fhi_class`, `by_runoff_status`). `rain_mode="none"` gives the static part only (no forecast needed).

### Decisions (with reasons)

1. **Distance = school point to query point** (not cells), because the question is about schools; the school's indicators still use its cell (I1) and the I2 windows.
2. **Group counts are counts only** (how many schools in each class / status). No ranking by risk, no score (T10).
3. **Coverage honesty:** the layer covers Nablus Governorate only; outside it the tool warns `outside_school_layer_coverage`, and "no school found" says that the layer is Nablus-only (`no_results`, not "there are no schools").
4. Arabic names that are Latin text in the source are shown as `null` (A4, decision 4).

### Tests

- `pytest tests/test_mcp_schools.py -q` → **10 passed** (first run).
- Full suite: **297 passed** (287 + 10), 0 failed, 0 skipped.
- Covered: selection equals an independent geopandas distance selection (1,000 m around NBL-1145), sorted, NBL-1145 first at 0 m; all schools within 1,500 m equal the Step 5.1 table (class, Q at 80 mm, 500 m coverage); counts add up; radius required (`needs_radius`) and validated (4 bad values); Ramallah → `no_results` with the Nablus-only note; limit + `more_results_not_shown` + 4 bad limits; no forecast for tomorrow → `no_forecast`; rain inputs with `none` rejected; static-only mode has no runoff fields or runoff limitations; no Latin text shown as Arabic; geometry roles, sources, limitations, units.

---

## A7 — MCP server, protocol tests, MCP Inspector, documentation, review

**Status:** ✅ done · **Start:** 2026-12-14 01:28 · **End:** 2026-12-14 01:39

**Objective:** expose the 6 tools through a real MCP server, prove that they work through the protocol (not only as Python functions), and document everything for Zaina, Basmala, the agent and the website.

### Files

- Created: `mcp_server/server.py`, `tests/test_mcp_server.py`, `docs/MCP_TOOLS.md`, `docs/MCP_PART_A_REVIEW.md`.
- Modified: `docs/PLAN.md` (8.1 status; the 8.2 block inserted in A0 had split 8.1 from its "Outputs / Validation" lines — moved below them), `docs/REQUIREMENTS_TRACEABILITY.md` (12 statuses + Part A table), `docs/PROGRESS_REVIEW.md` (8.1 / 8.2 rows, progress 14 Dec), `docs/DATA_SOURCES.md` (GeoNames and gazetteer rows), `data/README.md` (2 folders).
- `docs/METHODOLOGY.md` was **not** changed: no scientific method changed; the tool-level rules (cell rule for circles, G1 union, coverage) are documented in `docs/MCP_TOOLS.md` §2.

### Server (`mcp_server/server.py`)

- `MCPServer("school-flood-screening")` (mcp 2.3.0; the 1.x name was `FastMCP`), stdio transport: `python -m mcp_server.server`.
- 6 tools with titles, descriptions written for the agent, typed and described parameters (pydantic `Field`), annotations `read_only_hint=True`, `destructive_hint=False`, `idempotent_hint=True`, `open_world_hint=False`, structured output (`dict`).
- Server `instructions` tell the agent the rules: search names first; continue only with "resolved" or the user's choice; ask for a radius on `needs_radius`; tomorrow only unless the user asks for another date; never combine, never "safe", always the disclaimer.
- The internal `now` argument (used by tests to fix the clock) is not exposed to clients.

### Tests and verification

| Check | Command | Result |
| --- | --- | --- |
| Protocol tests (in-process `mcp.Client(server)` + **stdio subprocess** `StdioServerParameters(python -m mcp_server.server)`) | `pytest tests/test_mcp_server.py -q` | **5 passed**: 6 tools listed with schemas and read-only annotations; every tool called over both transports with QGIS-matching values (Nablus 60,507 cells, Q 25.289, mean Q 6.566, class cells, NBL-1145 first); tool errors keep the result format; wrong types rejected by the MCP layer (`isError: true`) |
| Full suite | `pytest -q` | **302 passed**, 0 failed, 0 skipped (12.7 s); after one more A2 test added during the final review (school without a PCBS code): **303 passed** |
| MCP Inspector v1 (CLI) | `npx -y @modelcontextprotocol/inspector --cli … --method tools/list` | **failed to start**: npm resolved version 1.0.9 and it crashed with "Cannot find module 'rxjs'" (inside the Inspector package; our server was not reached) |
| MCP Inspector v2.19.0 (CLI, non-interactive) | `npx -y @modelcontextprotocol/inspector@2 --cli <venv python> -m mcp_server.server --method tools/list` and `--method tools/call --tool-name <tool> --tool-arg …` for all 6 tools | **tools/list: 6 tools; tools/call: 6 of 6 `isError: false`, `ok: true`** (search_places "بيت فوريك" → Bayt Fūrīk; resolve_study_area Nablus 605.07 km²; point_query NBL-1145 80 mm; runoff_scenario Nablus 80 mm mean 6.57 mm, 3,973,143 m³; area_by_class Nablus 57.48 % High; schools_near 12 schools). Outputs were saved in the session scratchpad only (temporary). |

- The **interactive** Inspector web page was **not** opened (it needs a browser and clicks). Manual steps are in `docs/MCP_TOOLS.md` §1.
- `npx` downloaded the Inspector into the npm cache (`%LOCALAPPDATA%\npm-cache\_npx`); it is not a project dependency and nothing was added to `requirements.txt`.

### Problems

- Inspector v1 crash (above) → v2 used.
- PLAN.md layout slip from A0 found and fixed (above).

### Final addition (≈ 01:37)

While checking the required test list for the review, "missing PCBS codes" was only covered by a count. Added `test_school_without_pcbs_code_is_reported_not_invented` to `tests/test_mcp_search.py` (247 schools without a code; NBL-1145 shows `pcbs_code: null` and the note). `tests/test_mcp_search.py`: **58 passed**; full suite **303 passed**.

## Stage 4 — corrections of the independent review (15 Dec, on `integration-2026-12-15`)

Findings F01–F10 of the independent review were corrected under Zaina's Stage 4 authorisation (F08 data part deferred until the PCBS files are received). Everything — finding, root cause, change, files, tests, results, compatibility — is in `docs/MCP_PART_A_FIXES.md`; the tool contract in `docs/MCP_TOOLS.md` was updated to match. Full suite after Stage 4: 444 collected, **428 passed, 0 failed, 16 skipped** (10 PCBS + 6 RAG data tests, skipped because the data were not received; not counted as passed).
