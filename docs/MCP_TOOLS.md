# MCP tools — Part A

**Status:** Part A tools implemented 2026-12-14 (Asia/Hebron); 6 of the 13 planned tools (the plan table has 12 rows because `list_layers` and `describe_layer` share one row; they are two tools). Part B (`list_layers`, `describe_layer`, `school_profile`, `schools_in_area`, `aggregate`, `pcbs_indicator`, `search_documents`) implemented 2026-12-15 (§3B): 13 tools. Pre-agent stabilization 2026-12-15: `docs/PRE_AGENT_STABILIZATION.md`.
**Corrections of 15 Dec (Stage 4, findings F01–F10 of the independent review):** see `docs/MCP_PART_A_FIXES.md`. The contract below includes them: layer-specific coverage (F04), named denominators (F05), all/displayed school summaries (F06), `< 0.001 mm` display (F07), search counts (F09), `distance_basis`, `internal_error`, one location form, CRS spellings (F10).
**Code:** `mcp_server/` · **Tests:** `tests/test_mcp_*.py` · **Build log:** `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`

This file is the contract between the tools, the agent (Step 9.1) and the website (Step 9.2). Every number a user sees comes from these tools, which wrap the validated project code in `src/`. The language model never computes a number.

---

## 1. Running the server

```powershell
.venv\Scripts\python scripts\build_gazetteer.py      # once, after the data are in place (≈ 3 s)
.venv\Scripts\python -m mcp_server.server             # MCP server, stdio transport
```

- Requirements: the data folders of `data/README.md`, the GeoNames snapshot in `data/external/geonames/<date>/` (see `docs/DATA_SOURCES.md`) and `mcp` 2.3.0 (`requirements.txt`). Note: mcp 2.x calls the server class `MCPServer` (it was `FastMCP` in 1.x).
- The server reads data only. It writes nothing. It never calls the internet: forecasts are read from the runs on disk; they are refreshed separately by Step 8.2 (`scripts/refresh_forecast.py`, `docs/FORECAST_REFRESH.md`), never by the server.
- **MCP Inspector, interactive:** `npx @modelcontextprotocol/inspector .venv\Scripts\python.exe -m mcp_server.server` opens a web page; choose a tool, fill in the arguments, click "Run Tool".
- **MCP Inspector, command line** (used on 14 Dec, version 2.19.0):
  `npx -y @modelcontextprotocol/inspector@2 --cli <path>\.venv\Scripts\python.exe -m mcp_server.server --method tools/call --tool-name area_by_class --tool-arg "area={\"type\":\"governorate\",\"pcode\":\"PSE.001.004\"}"`.
  Version 1 (`@1.0.9`) failed to start on this machine ("Cannot find module 'rxjs'"); use `@2`.

## 2. Common rules for all tools

### 2.1 Result format (`mcp_server/responses.py`)

Every successful call returns:

| Key | Content |
| --- | --- |
| `ok` | `true` |
| `tool`, `schema_version` | tool name, `"1.0"` |
| `query` | the inputs as received, plus a **normalised** form (`area_normalized`, `location_normalized`) that the agent can reuse for follow-ups ("change to 800 m") |
| `simple` | what a non-expert needs: plain sentences in English and Arabic (`message_en`, `message_ar`) and rounded values |
| `technical` | all values, cell numbers, rules used, run ids, coordinates (for the "technical details" panel) |
| `units` | unit of every numeric field |
| `fields` | plain English and Arabic description of each technical term used (`glossary.py`) |
| `warnings` | short codes (§2.5) |
| `limitations` | `[{key, en, ar}]` from one central list (§2.6) |
| `disclaimer` | `{en, ar}`: screening only, not an official warning, zero modelled runoff is not a guarantee of safety, a high susceptibility class does not mean a flood on a given day |
| `sources` | `[{key, name, licence, date, url}]` of the data used |
| `crs` | analysis CRS EPSG:28191; GeoJSON output in EPSG:4326 |
| `geometry` | GeoJSON (EPSG:4326, `[lon, lat]`) or `null` |

A failed call returns `{ok: false, tool, schema_version, query, error: {code, meaning, message_en, message_ar, candidates?, details?}, disclaimer}`. A wrong **type** (e.g. text where a number is expected) is rejected earlier, by the MCP layer, with `isError: true` and a validation message; range and meaning checks give the format above.

### 2.2 Error codes

| Code | When | What the agent does |
| --- | --- | --- |
| `invalid_input` | missing value, out of range, wrong combination (e.g. a radius with a governorate) | explain, ask again |
| `unknown_place` | no match in the gazetteer | ask for another spelling / a nearby place |
| `ambiguous_place` | several places, or only uncertain matches; `candidates` listed | ask the user to choose (one question) |
| `needs_radius` | a named point or a point without a distance | ask for a distance; never choose one |
| `outside_coverage` | no cell with any flood data: outside the grid or outside the West Bank data (e.g. Gaza) | say the data cover the West Bank only |
| `no_data` | a NoData cell, or an area inside the study area where the layer the tool needs has no value (F04; never shown as 0) | say there are no data for that layer there |
| `no_forecast` | no run for the requested day (default: tomorrow); `details.latest_available` describes the newest run | say so; offer the archived day only if the user wants it |
| `no_results` | valid question, nothing found (e.g. no school within the distance) | say so, with the reason given |
| `too_large` | map geometry above the size limit | offer a smaller area or the numbers without the map |
| `data_unavailable` | a local dataset is missing (named relative to the project folder; no local home path is shown), or a locality has no verified location | say what is missing |
| `internal_error` | an unexpected software failure (F10.12); a generic message, no exception text or path | say the tool failed; never read it as "no data" or "no flood" |
| `incompatible_geography` | (Part B, `pcbs_indicator`) PCBS does not publish the indicator for that kind of geography (a drawn area, or e.g. schools for a locality); `details.published_levels`, and `parent` when known | say at which level the value exists; never estimate, divide or move a value |

### 2.3 Area descriptor (input of `resolve_study_area`, `runoff_scenario`, `area_by_class`)

| Form | Example | Notes |
| --- | --- | --- |
| governorate | `{"type":"governorate","name":"نابلس"}` or `{"type":"governorate","pcode":"PSE.001.004"}` | COD-AB polygon; no radius allowed |
| place name + distance | `{"type":"name","name":"بيت فوريك","radius_m":1000}` | name must resolve to exactly one place (`search_places` rules) |
| place id + distance | `{"type":"place","place_id":"gn:284339","radius_m":1000}` | id from `search_places`; a governorate id gives the polygon |
| point + distance | `{"type":"point","lat":32.2,"lon":35.3,"radius_m":500}` or `{"type":"point","x":174211,"y":180788,"radius_m":500}` | x / y in EPSG:28191; lat/lon **or** x/y, not both (F10.13) |
| drawn polygon | `{"type":"polygon","geojson":{…},"crs":"EPSG:4326"}` | Polygon / MultiPolygon, Feature or a one-feature collection; `crs` EPSG:4326 (default) or EPSG:28191, any letter case; `OGC:CRS84` and the URN forms are accepted as EPSG:4326 (F10.14); any other CRS → `invalid_input`; ≤ 10,000 vertices; self-crossing shapes are rejected, not repaired |
| whole study area | `{"type":"study_area"}` | all cells with S or FHI data (563,636 cells) |

**Cell rule (A3):** a 100 m cell belongs to an area when its **centre** lies inside. Circles use the exact distance (centre of cell to centre point ≤ radius). Around a **school** the centre point is the centre of the school's cell, so 250 m / 500 m = the 21 / 81 cells of I2. Around other points the point itself is the centre. `radius_m`: 0 < r ≤ 20,000 m (input check only).

**Coverage (layer-specific, F04, approved 15 Dec):** each tool counts the cells valid for the layer it needs: `area_by_class` → FHI; `runoff_scenario` → soil storage S (then R and Q); `resolve_study_area` → S or FHI. The headline `data_coverage_pct` / `coverage_status` (`coverage_layer` says which layer) is that share; `fhi_coverage_pct` and `soil_coverage_pct` are always given as well, and `technical.coverage_by_layer` has the counts (`valid_cells`, `nodata_cells_in_study_area`). No cell with any flood data → `outside_coverage`; cells in the study area but none with the needed layer → `no_data`; fewer than all → warning `partial_coverage`; `resolve_study_area` adds `fhi_nodata_cells_in_area` / `soil_nodata_cells_in_area`. Status `ok` (≥ 80 %), `partial` (50–80 %), `insufficient` (< 50 %) as A4. West Bank: 1,610 cells have S but no FHI, 166 have FHI but no S.

**Areas (F05):** `area_km2` / `area_dunum` (1 dunum = 1,000 m²) count whole 100 m cells (cell-centre rule); `area_geometry_km2` is the exact area of the drawn shape or circle (they differ, most for small areas: 250 m circle = 0.196 km², 21 cells = 0.21 km²); `technical.area_geometry_outside_grid_km2` is the part of the shape outside the data grid (not counted in any cell); `study_area_cells` / `cells_outside_study_area` split the cells inside the grid.

### 2.4 Rain input (`point_query`, `runoff_scenario`, `schools_near`)

| Argument | Meaning |
| --- | --- |
| `rain_mode="forecast"` (default) | **tomorrow's** forecast (local day 00:00–24:00 Asia/Hebron, T11), ECMWF IFS 9 km via Open-Meteo, from the run on disk |
| `forecast_date="YYYY-MM-DD"` / `run_id` | only when the user asks for another day; a past day is labelled ARCHIVED (warning `forecast_archived`, limitation `archived_forecast`) |
| `rain_mode="scenario"` + `scenario_mm` | hypothetical: the same rain on every cell; 0–500 mm (input check, not a hazard threshold) |
| `rain_mode="none"` | `schools_near` only: susceptibility without rain |

Selection rule (`mcp_server/data.py`): the pointer file `data/processed/forecast_latest.json` (written by Step 8.2) is read on every call and preferred if valid; otherwise runs are discovered from their metadata. **Without a run for tomorrow the answer is `no_forecast`, never an older run.** Runs without a local forecast day (pre-T11 format) are ignored. Forecast and scenario arguments cannot be mixed (`invalid_input`).

**Forecast bundle check (F01, F10.1–F10.5, 15 Dec):** every R / Q pair — from the pointer or from discovery — passes the shared validator `src/forecast_bundle.py::validate_bundle` (also used by `src.schools.screening_for_run`): both rasters exist and are on the master grid in EPSG:28191; both metadata files exist; Q's `R_source` names this R file; both name the same `window_local_date`; and every provenance field present in both (`run_id`, `model`, `init_utc`, window start / end / hours, `timezone`) is equal. The pointer must also agree with the metadata (date and run id); it never fills in missing metadata. A run whose metadata is unreadable or inconsistent is skipped and listed in `details.skipped_runs` (warning `forecast_runs_skipped`); the other runs stay usable. `latest_available` is the newest by (day, initialisation time). Rasters are cached by file identity (resolved path, modification time in ns, size), so a refreshed or replaced file is picked up without restarting the server.

**Stabilization (15 Dec, `docs/PRE_AGENT_STABILIZATION.md`):** the check is now `validate_published`. New bundles (`bundle_schema 2`) must carry every provenance field in R **and** Q, well formed and with a coherent window, and are visible only when their completion manifest exists and every listed file still matches (AUD2-F04 / F05). Legacy bundles (model runs before 2026-12-15 00:00 UTC) follow the legacy rules. The pointer is read by `load_pointer` (AUD2-F06): any wrong content becomes `forecast_pointer_invalid`, never an exception.

**Forecast freshness (AUD2-F03):** every forecast answer carries `simple.model_run_utc`, `simple.model_age_hours`, `simple.provider_check` and `technical.forecast_freshness`:
- `forecast_day`, `targets_tomorrow`, `freshness_status`;
- `model_run_utc`, `published_utc` (+ `published_utc_source`), `model_age_hours`, `provenance_schema`;
- `latest_local_validated`, `is_newest_local_run`, `newer_local_run_for_same_day`;
- `provider` {`status`: `latest_run_at_last_check` | `newer_run_on_provider` | `unverified`, `latest_run_utc`, `checked_utc`, `newer_run_on_provider`, `newer_run_applies_to_this_day` (true only when the day has not started yet: a newer model run never replaces a historical or already-started day; the warning `forecast_newer_model_run_exists` is given only then), `note`};
- `last_refresh_attempt`, `last_successful_refresh`, `refresh_status`, `refresh_reason`.

The server never contacts the provider: it reads `data/processed/forecast_refresh_status.json` written by the refresh. No freshness threshold is applied.

**`forecast_date` + `run_id` (F02):** `forecast_date` must be a real calendar date `YYYY-MM-DD`; `run_id` must not be empty; if both are given they must name the same day, otherwise `invalid_input` ("run_id and forecast_date name different days").

### 2.5 Warning codes

`partial_coverage`, `includes_latrun_no_mans_land`, `cells_outside_governorates`, `forecast_archived`, `forecast_today`, `forecast_later`, `forecast_pointer_invalid`, `forecast_runs_skipped`, `forecast_newer_model_run_exists`, `forecast_newer_local_run_exists` (AUD2-F03), `partial_nodata`, `neighbourhood_partial_coverage`, `schools_outside_nablus_not_in_layer`, `outside_school_layer_coverage`, `fhi_nodata_cells_in_area`, `soil_nodata_cells_in_area`, `some_results_outside_coverage`, `some_results_without_location`, `more_results_not_shown` (only when results of the displayed kind were cut by `limit`, F06 / F09), `postgis_unavailable_files_used` (PostGIS was requested but the local files answered; reason in `technical.school_selection`), `documents_index_outdated` (`search_documents`: a corpus document changed after the index was built; `technical.index` names it; rebuild with `scripts/build_rag_index.py`; Basmala, 16 Dec, AUD2-F08), `pgvector_unavailable_files_used` (`search_documents`: `SFR_RAG_BACKEND=pgvector` was set but the index files answered; reason in `technical.index.store`; Basmala, 17 Dec, `docs/PGVECTOR_PLAN.md` §5).

### 2.6 Limitation keys (texts in `responses.py`, English + Arabic)

`static_vs_forecast`, `rain_9km`, `no_intensity`, `single_run`, `no_routing`, `no_drainage`, `dry_soil_S`, `not_validated`, `cell_100m`, `schools_2015_nablus`, `school_point`, `named_points`, `scenario_hypothetical`, `archived_forecast`, `provider_run_unverified` (AUD2-F03), `pcbs_published_level`, `documents_limited`. Each tool adds the ones that apply to its answer.

### 2.7 Scientific rules enforced by every tool

- FHI class (static susceptibility) and modelled runoff are separate blocks; no combined score, no probability, no risk or safety class (T10).
- The only runoff boundary is Q > 0, i.e. R > Ia = 0.2 S (T4, T13). FHI classes use the approved breaks 3.77 / 4.63 / 5.13 / 5.65 after rounding to 2 decimals (T2).
- NoData is never 0 (T5). Runoff is described as "computed in / near a cell", never as "reaching a school" (no routing, T15).
- Every percentage names its base (F05): `pct_of_valid_area_*` = of the cells with data; `pct_of_whole_area_*` = of all the area's cells; `pct_of_area_with_data`. Cells without data are unknown, never counted as "no runoff" or as a class.
- Runoff depth display (F07, presentation only, no threshold): `simple` gives runoff rounded to 3 decimals, but a positive Q below 0.001 mm is shown as `"< 0.001 mm"` (`*_display` fields, Arabic `"< 0.001 مم"`) and its number is never rounded to 0; `technical` keeps the full-precision values (R, S, Ia, R − Ia, Q, I2 means and maxima). The runoff status (Q > 0) is unchanged.
- No radius, distance or rain amount is ever chosen for the user.

### 2.8 How the agent and the website use the results

- **Agent (Step 9.1):** call `search_places` for any place name; continue only with `resolution = "resolved"` or the user's choice; turn `needs_radius` / `ambiguous_place` into one question; keep `query.*_normalized` for follow-ups; answer from `simple`, always add the disclaimer and the listed limitations; never restate numbers that are not in the result.
- **Website (Step 9.2):** the text answer uses `simple.message_ar` (Arabic first); `simple` fields fill the summary card; a collapsible "technical details" panel shows `technical`, `units` and `fields`; `geometry` is drawn on the Leaflet map (features carry a `role`: `area`, `query_point`, `cell_100m`, `search_circle`, `school`, `fhi_class`, `runoff_cells`); `sources` go to the credits line (GeoNames and Open-Meteo require attribution); `warnings` can be shown as small notes.

---

## 3. Tools

### 3.1 `search_places`

**Purpose / why:** users name places in Arabic or English, with many spellings. The tools need one certain place. **Requirement:** M2c, M3b (autocomplete), M3d; gap G3.

**Inputs**

| Name | Type | Required | Rules |
| --- | --- | --- | --- |
| `query` | string | yes | 1–100 characters |
| `kinds` | list of `governorate`, `locality`, `school`, `populated_place` | no | filter |
| `governorate` | string | no | must be an exact governorate name or pcode |
| `mode` | `search` \| `autocomplete` | no (search) | autocomplete = prefix suggestions |
| `limit` | integer | no (10) | 1–50 |

**Output:** `simple.resolution` = `resolved` / `ambiguous` / `needs_confirmation` / `suggestions`; `simple.results[]` with `place_id`, `kind` (+ English / Arabic label), names, governorate, `what_it_is_en/ar` (area with a boundary / point without a boundary / known but no verified location / outside the study area), `in_study_area`, `in_school_layer_coverage`, `certain`, `match_quality` (`exact` / `variant` / `approximate`); counts (F09): `n_exact` (equal after normalisation), `n_variant` (same transliteration skeleton), `n_approximate` (prefix, word, fuzzy), `n_candidates`, `n_displayed`, `truncated`, `n_not_displayed_lower_quality`, `displayed_scope` — when a place is resolved or ambiguous only its exact matches are listed and the lower-quality candidates are counted, not called "more results" (the field `n_found` was removed); `technical.results[]` with geometry type, coordinates (WGS84 and EPSG:28191), source, source id and date, PCBS code, school id, GeoNames feature code, link status, match type and score; `geometry` = points of the places that have a location.

**Data:** `data/processed/gazetteer/gazetteer.csv` built by `scripts/build_gazetteer.py` from COD-AB ADM2 (17 polygons), MoE schools 2015 (2,359 points), MoE locality names + PCBS codes (422), GeoNames PS populated places (1,272, CC BY 4.0, snapshot of 2026-12-13). PCBS locality polygons are not used (not verified).

**Functions:** `gazetteer.normalize`, `skeleton`, `build_index`, `load_index`, `search`; `search_places.place_record`.

**Matching:** normalised names (Arabic hamza / madda / tashkeel / tatweel, ة→ه, ى→ي, Arabic digits; Latin accents, apostrophes; the article ال / al- / el-; school abbreviations). Tiers: exact → variant (consonant skeleton of a Latin spelling) → prefix → whole word → fuzzy (difflib ≥ 0.80). **Only one exact match resolves a place.** Ranking: governorate, locality, school, GeoNames place; Israeli settlements (GeoNames `STLMT`) last; places in the study area first.

**Locality locations:** a MoE locality gets a point only if one GeoNames populated place has the same normalised Arabic name and lies within 3,000 m of a school of that locality (matching-quality tolerance). Otherwise (F08, 15 Dec) it gets a **representative point inside its PCBS locality polygon** (`location_method = pcbs_polygon_representative_point`). The polygon is joined by code, never by name, and is used only when at least one of the locality's own schools lies inside it. This point is not the town centre; the tool says so in `what_it_is_en/ar`. Otherwise the locality is "unlocated" (no coordinates are invented). Measured: 416 of 422 located (324 GeoNames, 92 PCBS); 6 unlocated (e.g. بيت عنون `loc:502680`); Nablus 26 of 26 (23 + 3). Each locality row has `location_method`, `location_check` and `name_en_source` in `technical`. English "Beita" is ambiguous: `loc:151215` (PCBS locality) and `gn:284361` (Baytā at Taḩtā, GeoNames).

**Errors:** `invalid_input`, `unknown_place`, `data_unavailable`.
**Limitations:** `named_points` when a result is a point.

**Examples:** "أين تقع بيت فوريك؟" / "Where is Beit Furik?" → `resolved`, `gn:284339`, Nablus. "نابلس" → `ambiguous`: Nablus Governorate (area) or Nablus city (point). "Naplus" → `needs_confirmation`. "جبع" → `ambiguous` (Jenin, Jerusalem); with `governorate="Jenin"` → `resolved`.

```json
{"ok": true, "tool": "search_places",
 "simple": {"resolution": "resolved",
  "message_en": "Found one place: Bayt Fūrīk (city, town or village (GeoNames)).",
  "message_ar": "تم العثور على مكان واحد: بيت فوريك (مدينة أو بلدة أو قرية (GeoNames)).",
  "results": [{"place_id": "gn:284339", "kind": "populated_place", "name_ar": "بيت فوريك", "name_en": "Bayt Fūrīk",
               "governorate_en": "Nablus", "what_it_is_en": "a point without a boundary: give a distance (e.g. 500 m) to analyse around it",
               "in_study_area": true, "in_school_layer_coverage": true, "certain": true, "match_quality": "exact"}],
  "n_exact": 1, "n_variant": 0, "n_approximate": 1, "n_candidates": 2, "n_displayed": 1, "truncated": false,
  "n_not_displayed_lower_quality": 1, "displayed_scope": "exact matches only"}}
```

**Website:** search box with autocomplete (`mode="autocomplete"` while typing); a choice list for `ambiguous`; place pins on the map.

### 3.2 `resolve_study_area`

**Purpose / why:** one checked "where" for every area question: size, coverage and governorates before any analysis. **Requirement:** M2c, M2f (3), M2g, R-C, R-F.

**Input:** `area` (area descriptor, §2.3).
**Output:** `simple`: label, `area_km2`, `area_dunum`, `area_geometry_km2`, `data_coverage_pct` (S or FHI), `fhi_coverage_pct`, `soil_coverage_pct`, `coverage_status`, governorates with share, message. `technical`: cells, valid cells, `study_area_cells`, `cells_outside_study_area`, `coverage_by_layer`, cell and geometry areas, `area_geometry_outside_grid_km2`, `area_rule`, cells outside governorates, Latrun cells, centre and radius, notes, place details. The descriptor can be reused by `runoff_scenario` and `area_by_class`; `schools_near` takes a location, not an area descriptor (F10.8). `query.area_normalized` for reuse. `geometry`: outline (simplified by 20 m for display only).
**Data / functions:** COD-AB, S and FHI rasters, gazetteer; `areas.resolve`, `coverage`, `require_coverage`, `display_geometry`; reuses `src.grid.polygon_mask`, `cell_of`, `cell_center`.
**Errors:** `invalid_input`, `needs_radius`, `ambiguous_place`, `unknown_place`, `outside_coverage`, `too_large` (> 10,000 vertices), `data_unavailable`.
**Limitations:** `cell_100m` (+ `named_points`, `school_point`).
**Validation:** Nablus = 60,507 cells (QGIS §7), 605.0 km²; NBL-1145 + 250 / 500 m = the 21 / 81 I2 cells.

**Examples:** "ما مساحة محافظة نابلس؟" / "How big is Nablus Governorate?" → 605.07 km² (cells), 605,070 dunums, coverage 100 %. "المنطقة حول بيت فوريك" without a distance → `needs_radius`:

```json
{"ok": false, "tool": "resolve_study_area",
 "error": {"code": "needs_radius",
  "message_en": "'Bayt Fūrīk' is a point without a boundary. Please give a distance in metres (for example 250, 500 or 1000 m) to analyse the area around it.",
  "message_ar": "'بيت فوريك' نقطة بدون حدود. الرجاء تحديد مسافة بالمتر (مثل 250 أو 500 أو 1000 م) لتحليل المنطقة المحيطة بها."}}
```

**Website:** draws the outline; shows the size and coverage; keeps `area_normalized` as the current selection.

### 3.3 `point_query`

**Purpose / why:** "what do the data say here?" for a clicked point, a school or a named place. **Requirement:** M2d, M4 (point lookup), R-T, R-U.

**Inputs:** `location` — exactly one form: `{lat, lon}`, `{x, y}` in EPSG:28191, `{place_id}` or `{name}`; several forms at once → `invalid_input` (F10.13); rain arguments (§2.4).
**Output:**
- `simple.static_susceptibility`: FHI class 1–5 with English / Arabic label, FHI value, meaning;
- `simple.modelled_runoff`: runoff status (T13) with a short label and a sentence, rain, "soil holds first" (Ia), runoff Q (`runoff_mm`, `runoff_display`, `runoff_display_ar`, F07), share of cells with runoff within 250 / 500 m;
- `simple.rain_source`: forecast day, "is tomorrow", freshness label, or scenario label;
- `technical`: row / col, cell centre, S, Ia, R, R − Ia, Q (full precision, F07), I2 blocks (mean / max Q, % with runoff, valid cells, coverage), data status, rules;
- `geometry`: query point + outline of its 100 m cell.

**Data / functions:** S, FHI, forecast or scenario R and Q; `resolve_location`, `cell_report` = `src.schools.i1_values` + `neighbourhood_stats` + `src.screening.runoff_status` (the Step 5.1 / T13 code).
**Errors:** `invalid_input` (also a governorate given as a point), `ambiguous_place`, `unknown_place`, `outside_coverage`, `no_data`, `no_forecast`, `data_unavailable`. With `no_forecast`, `details.static_result` holds the part that needs no rain: place and FHI class, no rain or runoff value (17 Dec).
**Limitations:** `static_vs_forecast`, `no_routing`, `no_drainage`, `dry_soil_S`, `not_validated`, `cell_100m` + forecast (`rain_9km`, `no_intensity`, `single_run`, `archived_forecast`) or `scenario_hypothetical` + `school_point` / `named_points`.
**Validation:** NBL-1145 = QGIS §5.1 (cell 365/356, FHI 6.99 class 5, S 90, Ia 18, R 0.9 mm on 12 Dec, Q 25.289474 mm at 80 mm); all 323 schools of the Step 5.1 tables reproduced. At 18.1 mm: Q ≈ 0.000111 mm, status `runoff_at_school`, shown as `"< 0.001 mm"` (F07).

**Examples:** "هل يتوقع جريان عند مدرسة NBL-1145 غدًا؟" / "Is runoff expected at school NBL-1145 tomorrow?". Asked on 11 Dec (forecast for 12 Dec):

```json
{"ok": true, "tool": "point_query",
 "simple": {"governorate_en": "Nablus",
  "rain_source": {"mode": "forecast", "forecast_day": "2026-12-12", "is_tomorrow": true, "label_en": "current forecast for tomorrow (2026-12-12)"},
  "static_susceptibility": {"fhi_class": 5, "class_en": "Very high", "class_ar": "مرتفعة جدًا", "fhi": 6.99},
  "modelled_runoff": {"status": "no_modelled_runoff",
   "status_en": "No runoff computed within 500 m (not a guarantee of safety)",
   "explanation_en": "No runoff is computed in this cell or within 500 m. This does NOT guarantee safety: water from upslope, wadis or streets and blocked drains are not modelled.",
   "rain_mm": 0.9, "soil_holds_first_mm": 18.0, "runoff_mm": 0.0, "runoff_display": "0 mm"}}}
```

Asked on 14 Dec, when no run for 15 Dec exists: `no_forecast` with "The latest available forecast is for 2026-12-13 (ARCHIVED forecast for 2026-12-13 (not current))".

**Website:** a card with two clearly separate parts ("susceptibility of the place" / "modelled runoff for tomorrow"), the freshness label, and the cell drawn on the map.

### 3.4 `runoff_scenario`

**Purpose / why:** runoff over an area for tomorrow or for "what if 80 mm falls?". **Requirement:** M2f (1), M2g, M4, G1, R-T.

**Inputs:** `area` (§2.3), rain arguments (§2.4), `school_distance_m` (optional, 0–5,000 m, G1), `include_runoff_cells` (bool, map of cells with Q > 0, size-limited).
**Output:** `simple`: area summary, rain source, `valid_area_km2`, `nodata_area_km2`, `pct_of_area_with_data`, `pct_of_valid_area_with_runoff` (of the cells with data; was `pct_of_area_with_runoff`), `pct_of_whole_area_with_runoff` (of all the area's cells), area with runoff (km², dunums), mean rain, mean / max runoff (+ `*_display`, F07), volume (m³, cells with data), message (names the base, and says that cells without data are unknown, not zero); `schools.within / beyond` with the same named fields if requested. `technical.summary` = `src.runoff.runoff_summary` (valid cells, cells with runoff, cells where R > Ia, min Ia, max R − Ia, means, maxima, volume, runoff ratio; unchanged, 2-decimal) + exact mean / max Q and mean R + `area_cells`, `nodata_cells` (outside the study area / inside it).
**Coverage:** needs S (not FHI): an area with S but no FHI works; an area without S → `no_data` (F04).
**Volume:** 1 mm of runoff on one 100 m cell = 10 m³.
**Errors:** area errors, rain errors, `no_data`, `too_large`.
**Validation:** Nablus mean Q 0.85 / 6.566 / 13.10 mm at 50 / 80 / 100 mm (QGIS §6); archived 12 Dec R max 2.7, mean 1.174 mm.

**Examples:** "كم من محافظة نابلس ينتج جريانًا إذا هطل 80 مم؟" / "How much of Nablus Governorate produces runoff with 80 mm?" → 100 % of the cells with data (data cover 100 %), 605.07 km², mean 6.566 mm, ≈ 3,973,143 m³. With 10 mm: "No runoff is computed in any cell with data … the smallest Ia here is 18 mm. This does not guarantee that no flooding can happen." A 3 km square across the northern grid edge (80 mm): 9 km² drawn, 4.98 km² outside the grid, 3.9 km² of cells, data on 47.18 %: runoff on 100 % of the cells with data = 47.18 % of the whole area, "the other 2.06 km² have no data, so runoff there is unknown (not zero)".

**Website:** summary card + optional runoff-cell layer; within / beyond school table.

### 3.5 `area_by_class`

**Purpose / why:** "how much of this area is very highly susceptible?" (areas and %), optionally near schools. **Requirement:** M2f (1, 4), M2g, M4, Q2–Q4 / Q15 / Q17 of the brief, G1, G2.

**Inputs:** `area`, `school_distance_m` (optional), `include_geometry` (bool, class polygons).
**Output:** per class 1–5: cells, km², dunums, % of the cells with FHI data (`pct_of_valid_area`); `valid_area_km2`, `nodata_area_km2`, `pct_of_area_with_data`; NoData cells (outside the study area / inside it); message ("largest share of the area with FHI data … % in High or Very high … not a flood on a given day", plus the share without FHI data); within / beyond tables; class polygons (EPSG:4326).
**Coverage:** needs FHI (not S): an area with FHI but no S works; an area without FHI → `no_data` (F04).
**Limits:** class map ≤ 50,000 vertices (Nablus ≈ 24,500; whole West Bank ≈ 222,000 → `too_large`).
**Validation:** Nablus 0 / 1,505 / 14,380 / 34,777 / 9,845 cells; West Bank 43,425 / 84,800 / 158,312 / 205,640 / 69,849 (QGIS §2, §7); class polygons cover exactly the counted cells.

**Examples:** "ما نسبة المساحة عالية القابلية للفيضان في نابلس؟" / "What share of Nablus is highly susceptible?" → High 57.48 %, Very high 16.27 %; 73.75 % High or Very high. "… within 500 m of schools?" → `school_distance_m=500`.

**Website:** class map (5 colours, legend from `class_en/ar`), table; within / beyond comparison.

### 3.6 `schools_near`

**Purpose / why:** "which schools are near here and what do the data say for each?" — the school-focused question of the project. **Requirement:** M2e, M4 (nearby schools), Q8 of the brief; supports I1 / I2 for groups of schools.

**Inputs:** `location` (one form, as `point_query`; not an area descriptor), `radius_m` (required, 0–20,000 m), `rain_mode` (`forecast` / `scenario` / `none`) + rain arguments, `limit` (1–100, default 20).
**Output:** `simple.schools[]` nearest first: id, Arabic name (null if the source has Latin text there), English name, locality, directorate, authority, distance (m), `distance_basis`, FHI class, and with rain: runoff status, rain, runoff (+ `runoff_display`, F07), % of cells with runoff within 500 m; `simple.group` (F06): `schools_found`, `schools_shown`, `truncated`, `all_results_summary` (every school found: counts per class and per status, with `scope`) and `displayed_results_summary` (the listed schools only, with `scope`) — counts only, no score; the earlier unscoped `by_fhi_class` / `by_runoff_status` were removed; `technical.schools[]`: full I1 / I2 per listed school; `geometry`: query point, search circle (display only), school points.
**Distance (F10.11):** `distance_basis = "query_point_to_school_point"`: straight line from the query point to the school's MoE point, EPSG:28191 metres; included when ≤ radius. The school's values are those of the 100 m cell containing the school point, and its I2 windows are centred on that cell's centre (A3).
**Errors:** `invalid_input`, `needs_radius`, `ambiguous_place`, `unknown_place`, `no_results` (with "the school layer covers Nablus Governorate only" outside Nablus), `no_forecast`.
**Validation:** selection = an independent geopandas distance selection; values = Step 5.1 table.

**Examples:** "ما المدارس ضمن 500 م من مدرسة NBL-1145؟" / "Which schools are within 500 m of NBL-1145?" → 12 schools; with 80 mm all 12 `runoff_at_school`; classes: 11 Very high, 1 High. Within 5,000 m with `limit=5`: 172 found, 5 listed; `all_results_summary` counts all 172, `displayed_results_summary` the 5.

**Website:** school list (table), school points coloured by class or status, group counts.

---

## 3B. Part B tools (15 Dec)

Code: `mcp_server/tools/school_tools.py` (`school_profile`, `schools_in_area`, `aggregate`) and `mcp_server/tools/library_tools.py` (`list_layers`, `describe_layer`, `pcbs_indicator`, `search_documents`). They reuse the validated functions:
- school values: `point_query.cell_report` = `src.schools.i1_values` + `neighbourhood_stats` + `src.screening.runoff_status`;
- catalogue: `src.catalogue`;
- PCBS: `src.pcbs`;
- documents: `src.rag`.

The same result envelope, disclaimer and Stage 4 rules apply (named denominators, all vs displayed counts, "< 0.001 mm" display, `internal_error`, no home paths). All 13 tools are read-only. Implementation and verification record: `docs/MCP_PART_B.md`.

### 3.7 `school_profile`

**Purpose:** the two-part assessment card of ONE school (T13). **Requirement:** M2d, G7.
**Inputs:**
- `school`: `NBL-1145`, `sch:12111217` (from `search_places`), the Ministry code `12111217`, or a name in Arabic / English that must resolve to one school;
- `rain_mode`: `forecast` / `scenario` / `none`, with the rain arguments.

**Output:** `simple`:
- identity: names (Arabic null if the source has Latin text), authority, directorate, Ministry locality, `pcbs_locality` (code, names, method);
- `part1_static_susceptibility`: FHI value, class, meaning;
- `part2_modelled_runoff`: status, explanation, rain, Ia, runoff with display, and within 250 m / 500 m: % of cells with runoff, mean / max display, coverage;
- `shown_separately_*`.

`technical`: the full `cell_report`, x / y, row / col, rule text. Geometry: the school point.
**Errors:** `unknown_place`, `ambiguous_place` (candidates), `outside_coverage` (a Ministry school outside Nablus Governorate), `invalid_input`, `no_forecast`.
**Example:** NBL-1145 at 80 mm → part 1 FHI 6.99, class 5 Very high; part 2 Q 25.289 mm, `runoff_at_school`.

### 3.8 `schools_in_area`

**Purpose:** the schools inside a study area, each with both parts. **Requirement:** M2f (2), T14.
**Inputs:**
- `area` (area descriptor §2.3) and rain;
- `sort_by` (optional, T14): `Q`, `Q_mean_250`, `Q_max_250`, `pct_runoff_250`, `Q_mean_500`, `Q_max_500`, `pct_runoff_500` (largest first; ties by FHI value, higher first, then `school_id`; unknown values last), or `fhi` (a static ordering);
- `limit` (1–323, default 50).

**Inclusion rule** (`technical.inclusion_rule`):
- circle: distance from the centre to the school's point ≤ radius (the same set as `schools_near`);
- governorate / polygon: the school point lies inside or on the polygon;
- whole study area: the school's cell is in the study area.

**Output:**
- `simple.schools[]`: identity, `static_susceptibility`, `modelled_runoff`, and `sort_value` when sorted;
- `simple.sorting` (`applied`, `criterion`, message "relative order of the modelled values, not a risk ranking");
- `simple.group` with `all_results_summary` / `displayed_results_summary` (F06);
- geometry: area outline and school points.

**No runoff:** when no school has modelled runoff, the list is **not** sorted by the runoff indicator. Then `sorting.applied = false`, `offer = "fhi"` and the warning `sort_not_applied_no_runoff` is set.
**Errors:** area errors (§2.3), `no_results` (no school; outside Nablus it says the school layer covers Nablus only), `invalid_input` (unknown `sort_by`; a runoff `sort_by` with `rain_mode = none`), `no_forecast`.

### 3.9 `aggregate`

**Purpose:** counts per group. **Requirement:** M2h, G4.
**Inputs:**
- `group_by`: `fhi_class`, `runoff_status`, `directorate`, `authority` or `locality` (the PCBS polygon that contains the school point; `school_locality_nablus.csv`);
- optional `area` (default: all 323 schools);
- rain.

**Output per group:**
- `n_schools`;
- `by_fhi_class`, plus `by_runoff_status` with rain;
- `schools_with_q_data`, `schools_with_runoff_at_cell`;
- mean / max runoff at the school cells (with display);
- `technical.groups[].school_ids`.

Counts and plain statistics only: no score, no ranking.
**Example:** FHI class (all 323 schools) → 1 / 33 / 100 / 189 schools in classes 2 / 3 / 4 / 5; this equals the screening table.

### 3.10 `list_layers`, `describe_layer`

**Purpose:** layer discovery. **Requirement:** M2b.
**Output:**
- `list_layers`: 15 catalogue entries (`catalogue/layers.yaml`), including **`gazetteer`** (added 15 Dec).
- `describe_layer(layer_id)`:
  - the full entry;
  - `on_this_machine` (fixed path: exists; path template: matching files);
  - for `rain_forecast`, `runoff_q` and `school_screening`: `forecast_runs` with their `freshness_status`, `published_utc` and `provenance_schema`. Only `tomorrow` is tomorrow's forecast. Also `refresh_status` (last attempt / success / provider check, AUD2-F03).
- Unknown id → `invalid_input` with `details.available`.

### 3.11 `pcbs_indicator`

**Store (18 Dec):** `technical.statistics_store` = `{requested, used, fallback_reason}`: the CSV file (default) or PostgreSQL (`SFR_PCBS_BACKEND=postgres`). Inputs, values and rules are the same. A fallback carries the warning `postgis_unavailable_files_used`.

**Purpose:** a PCBS value. **Requirement:** M5.
**Inputs:**
- `indicator`: empty = the list of the 8 indicators and their published levels;
- `geography`: PCBS code, `PS` / `WB` / `GS`, COD-AB pcode, Ministry locality code, a `search_places` id (`gov:…`, `loc:…`) or an Arabic / English name;
- `period`: optional; default = the latest published.

**Output:**
- value, unit, period, data type, level, code, names, source title and link, note;
- `status = not_available_in_source` (value null, warning) when PCBS marks the cell "..".

**Rule:** values only at the published geography and period (`src.pcbs`). Nothing is divided among schools, summed into other areas or moved to another geography.
**Errors:**
- `incompatible_geography`: a drawn area, or a level PCBS does not publish (e.g. schools for a locality);
- `ambiguous_place`: candidates;
- `unknown_place`;
- `no_results`: period not available; `details.available_periods`;
- `invalid_input`: unknown indicator (`details.available`); missing geography;
- `data_unavailable`.

**Examples:**
- schools, نابلس → 347 (2024/2025); period 2014/2015 → 303;
- census, `loc:151215` / بيتا → 11,682 (2017);
- schools, `loc:151215` → `incompatible_geography`.

### 3.12 `search_documents`

**Purpose:** document passages with citations. **Requirement:** M2i, M6.
**Inputs:** `query` (Arabic or English, ≤ 500 characters), `k` (1–10).
**Output:**
- `simple.passages[]`: `cite` (document + PDF page, or section), title, page, printed page label, section, passage, url;
- `technical`: doc id, chunk id, score, cosine, and the scoring rule;
- `sources`: one per document, with its licence from the corpus manifest.

**No match:** below the calibrated score (0.62) or cosine 0.25 → `no_results` with `details.best_score` and `threshold`. A weak passage is never cited.
**Errors:** `invalid_input`; `data_unavailable` (index missing, or the embedding model is not provisioned in the resolved cache folder; the message names the variable, never a local path).
**Model cache (AUD2-F01):** resolved explicitly by `src/model_cache.py`: `$SFR_MODEL_CACHE`, else `$FASTEMBED_CACHE_PATH`, else the platform user cache folder (Windows `%LOCALAPPDATA%\fastembed_cache`). Passed to fastembed as `cache_dir` with `local_files_only=True`: the server never downloads during a request and works offline. Provision once: `python scripts/provision_rag_model.py` (`--check` tests an offline load). **Client contract (independent-audit follow-up, 15 Dec):** an MCP client MUST forward the folder it resolved, using `env=src.model_cache.client_env()` (`SFR_MODEL_CACHE` + `HF_HUB_OFFLINE=1`), or by hand in its `env` block, e.g. `"env": {"SFR_MODEL_CACHE": "D:\\models\\fastembed_cache"}`. A subprocess started without it falls back to its OWN platform default, which can be another or an empty folder (another account, a sandbox); working without forwarding is only a deployment check (`deployment` test marker), not a guarantee.
**Examples:** "ما هي طريقة رقم المنحنى لحساب الجريان؟" → Shadeed 2019 and Shadeed 2023 passages with PDF pages; "best pizza recipe in Rome" → `no_results`.

---

## 4. Tests

| File | Tests | What |
| --- | --- | --- |
| `tests/test_mcp_data.py` | 38 | result format, glossary, static layers, forecast discovery / selection / pointer / cache, rain context; F01, F02, F10.1–F10.5 |
| `tests/test_forecast_bundle.py` | 15 | shared forecast-bundle validator and strict CRS check (F01, F10.6) |
| `tests/test_mcp_search.py` | 58 | normalisation, matching rules, `search_places`, schools without PCBS code |
| `tests/test_mcp_areas.py` | 39 | area descriptors, `resolve_study_area` |
| `tests/test_mcp_point.py` | 27 | `point_query`, Step 5.1 tables |
| `tests/test_mcp_area_tools.py` | 30 | `runoff_scenario`, `area_by_class`, G1, G2 |
| `tests/test_mcp_schools.py` | 10 | `schools_near` |
| `tests/test_mcp_server.py` | 5 | all six tools through a real MCP client, in-process and over stdio |
| `tests/test_mcp_stage4_fixes.py` | 47 | regression tests of F04–F07, F09, F10.8, F10.11–F10.15 (15 Dec) |
| `tests/test_mcp_part_b.py` | 43 | the 7 Part B tools: screening-table equality (all 323 schools, archived 12 Dec run), T14 sorting and no-runoff rule, PCBS levels and errors, RAG citations and no-match, missing data, 13 tools in-process and over stdio (15 Dec) |
| `tests/test_gazetteer_f08.py` | 8 | F08 PCBS polygon locations (15 Dec) |
| `tests/test_mcp_part_b.py` (added) | +4 | AUD2-F01: cache resolution order; stdio subprocess with no cache variable, offline; explicit `env` forwarding; empty cache → structured `data_unavailable`, nothing downloaded |
| `tests/test_pre_agent_stabilization.py` | 84 | AUD2-F02–F06, F12: failure injection at every publication step (rollback, crash invisibility, quarantine recovery), screening required for `up_to_date`, provenance (missing / malformed / inconsistent / contradictory), pointer contract, freshness facts, CLI crash logging |

Tests that need data are marked `data` and skip on a machine without the rasters or the gazetteer.
