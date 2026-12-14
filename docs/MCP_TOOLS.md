# MCP tools — Part A

**Status:** Part A tools implemented 2026-12-14 (Asia/Hebron); 6 of the 12 planned tools. Part B (`list_layers`, `describe_layer`, `school_profile`, `schools_in_area`, `aggregate`, `pcbs_indicator`, `search_documents`) is not started.
**Code:** `mcp_server/` · **Tests:** `tests/test_mcp_*.py` · **Build log:** `docs/MCP_PART_A_IMPLEMENTATION_LOG.md`

This file is the contract between the tools, the agent (Step 9.1) and the website (Step 9.2). Every number a user sees comes from these tools, which wrap the validated project code in `src/`. The language model never computes a number.

---

## 1. Running the server

```powershell
.venv\Scripts\python scripts\build_gazetteer.py      # once, after the data are in place (≈ 3 s)
.venv\Scripts\python -m mcp_server.server             # MCP server, stdio transport
```

- Requirements: the data folders of `data/README.md`, the GeoNames snapshot in `data/external/geonames/<date>/` (see `docs/DATA_SOURCES.md`) and `mcp` 2.3.0 (`requirements.txt`). Note: mcp 2.x calls the server class `MCPServer` (it was `FastMCP` in 1.x).
- The server reads data only. It writes nothing. It never calls the internet: forecasts are read from the runs on disk; Step 8.2 will refresh them.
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
| `outside_coverage` | outside the West Bank data grid (e.g. Gaza) | say the data cover the West Bank only |
| `no_data` | a NoData cell (never shown as 0) | say there are no data there |
| `no_forecast` | no run for the requested day (default: tomorrow); `details.latest_available` describes the newest run | say so; offer the archived day only if the user wants it |
| `no_results` | valid question, nothing found (e.g. no school within the distance) | say so, with the reason given |
| `too_large` | map geometry above the size limit | offer a smaller area or the numbers without the map |
| `data_unavailable` | a local dataset is missing, or a locality has no verified location | say what is missing |

### 2.3 Area descriptor (input of `resolve_study_area`, `runoff_scenario`, `area_by_class`)

| Form | Example | Notes |
| --- | --- | --- |
| governorate | `{"type":"governorate","name":"نابلس"}` or `{"type":"governorate","pcode":"PSE.001.004"}` | COD-AB polygon; no radius allowed |
| place name + distance | `{"type":"name","name":"بيت فوريك","radius_m":1000}` | name must resolve to exactly one place (`search_places` rules) |
| place id + distance | `{"type":"place","place_id":"gn:284339","radius_m":1000}` | id from `search_places`; a governorate id gives the polygon |
| point + distance | `{"type":"point","lat":32.2,"lon":35.3,"radius_m":500}` or `{"type":"point","x":174211,"y":180788,"radius_m":500}` | x / y in EPSG:28191 |
| drawn polygon | `{"type":"polygon","geojson":{…},"crs":"EPSG:4326"}` | Polygon / MultiPolygon, Feature or a one-feature collection; `crs` EPSG:4326 (default) or EPSG:28191; ≤ 10,000 vertices; self-crossing shapes are rejected, not repaired |
| whole study area | `{"type":"study_area"}` | all cells with S or FHI data (563,636 cells) |

**Cell rule (A3):** a 100 m cell belongs to an area when its **centre** lies inside. Circles use the exact distance (centre of cell to centre point ≤ radius). Around a **school** the centre point is the centre of the school's cell, so 250 m / 500 m = the 21 / 81 cells of I2. Around other points the point itself is the centre. `radius_m`: 0 < r ≤ 20,000 m (input check only).

**Coverage:** valid cells = cells where S and FHI both have data. No valid cell → `outside_coverage`; fewer than all → warning `partial_coverage` with the share; status `ok` (≥ 80 %), `partial` (50–80 %), `insufficient` (< 50 %) as A4. Areas are reported from cells (`area_km2`, `area_dunum`, 1 dunum = 1,000 m²) and, in `technical`, from the geometry (`area_geometry_km2`).

### 2.4 Rain input (`point_query`, `runoff_scenario`, `schools_near`)

| Argument | Meaning |
| --- | --- |
| `rain_mode="forecast"` (default) | **tomorrow's** forecast (local day 00:00–24:00 Asia/Hebron, T11), ECMWF IFS 9 km via Open-Meteo, from the run on disk |
| `forecast_date="YYYY-MM-DD"` / `run_id` | only when the user asks for another day; a past day is labelled ARCHIVED (warning `forecast_archived`, limitation `archived_forecast`) |
| `rain_mode="scenario"` + `scenario_mm` | hypothetical: the same rain on every cell; 0–500 mm (input check, not a hazard threshold) |
| `rain_mode="none"` | `schools_near` only: susceptibility without rain |

Selection rule (`mcp_server/data.py`): the pointer file `data/processed/forecast_latest.json` (written by Step 8.2) is read on every call and preferred if valid; otherwise runs are discovered from their metadata. **Without a run for tomorrow the answer is `no_forecast`, never an older run.** Runs without a local forecast day (pre-T11 format) are ignored. Rasters are cached by run id and file modification time, so a refreshed run is picked up without restarting the server. Forecast and scenario arguments cannot be mixed (`invalid_input`).

### 2.5 Warning codes

`partial_coverage`, `includes_latrun_no_mans_land`, `cells_outside_governorates`, `forecast_archived`, `forecast_today`, `forecast_later`, `forecast_pointer_invalid`, `partial_nodata`, `neighbourhood_partial_coverage`, `schools_outside_nablus_not_in_layer`, `outside_school_layer_coverage`, `fhi_nodata_cells_in_area`, `some_results_outside_coverage`, `some_results_without_location`, `more_results_not_shown`.

### 2.6 Limitation keys (texts in `responses.py`, English + Arabic)

`static_vs_forecast`, `rain_9km`, `no_intensity`, `single_run`, `no_routing`, `no_drainage`, `dry_soil_S`, `not_validated`, `cell_100m`, `schools_2015_nablus`, `school_point`, `named_points`, `scenario_hypothetical`, `archived_forecast`. Each tool adds the ones that apply to its answer.

### 2.7 Scientific rules enforced by every tool

- FHI class (static susceptibility) and modelled runoff are separate blocks; no combined score, no probability, no risk or safety class (T10).
- The only runoff boundary is Q > 0, i.e. R > Ia = 0.2 S (T4, T13). FHI classes use the approved breaks 3.77 / 4.63 / 5.13 / 5.65 after rounding to 2 decimals (T2).
- NoData is never 0 (T5). Runoff is described as "computed in / near a cell", never as "reaching a school" (no routing, T15).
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

**Output:** `simple.resolution` = `resolved` / `ambiguous` / `needs_confirmation` / `suggestions`; `simple.results[]` with `place_id`, `kind` (+ English / Arabic label), names, governorate, `what_it_is_en/ar` (area with a boundary / point without a boundary / known but no verified location / outside the study area), `in_study_area`, `in_school_layer_coverage`, `certain`; `technical.results[]` with geometry type, coordinates (WGS84 and EPSG:28191), source, source id and date, PCBS code, school id, GeoNames feature code, link status, match type and score; `geometry` = points of the places that have a location.

**Data:** `data/processed/gazetteer/gazetteer.csv` built by `scripts/build_gazetteer.py` from COD-AB ADM2 (17 polygons), MoE schools 2015 (2,359 points), MoE locality names + PCBS codes (422), GeoNames PS populated places (1,272, CC BY 4.0, snapshot of 2026-12-13). PCBS locality polygons are not used (not verified).

**Functions:** `gazetteer.normalize`, `skeleton`, `build_index`, `load_index`, `search`; `search_places.place_record`.

**Matching:** normalised names (Arabic hamza / madda / tashkeel / tatweel, ة→ه, ى→ي, Arabic digits; Latin accents, apostrophes; the article ال / al- / el-; school abbreviations). Tiers: exact → variant (consonant skeleton of a Latin spelling) → prefix → whole word → fuzzy (difflib ≥ 0.80). **Only one exact match resolves a place.** Ranking: governorate, locality, school, GeoNames place; Israeli settlements (GeoNames `STLMT`) last; places in the study area first.

**Locality locations:** a MoE locality gets a point only if one GeoNames populated place has the same normalised Arabic name and lies within 3,000 m of a school of that locality (matching-quality tolerance). Otherwise it is "unlocated" (no coordinates are invented). Measured: 324 of 422 linked; Nablus 23 of 26.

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
               "in_study_area": true, "in_school_layer_coverage": true, "certain": true}], "n_found": 2}}
```

**Website:** search box with autocomplete (`mode="autocomplete"` while typing); a choice list for `ambiguous`; place pins on the map.

### 3.2 `resolve_study_area`

**Purpose / why:** one checked "where" for every area question: size, coverage and governorates before any analysis. **Requirement:** M2c, M2f (3), M2g, R-C, R-F.

**Input:** `area` (area descriptor, §2.3).
**Output:** `simple`: label, `area_km2`, `area_dunum`, `data_coverage_pct`, `coverage_status`, governorates with share, message. `technical`: cells, valid cells, cell and geometry areas, cells outside governorates, Latrun cells, centre and radius, notes, place details. `query.area_normalized` for reuse. `geometry`: outline (simplified by 20 m for display only).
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

**Inputs:** `location` (`{lat, lon}`, `{x, y}` in EPSG:28191, `{place_id}` or `{name}`), rain arguments (§2.4).
**Output:**
- `simple.static_susceptibility`: FHI class 1–5 with English / Arabic label, FHI value, meaning;
- `simple.modelled_runoff`: runoff status (T13) with a short label and a sentence, rain, "soil holds first" (Ia), runoff Q, share of cells with runoff within 250 / 500 m;
- `simple.rain_source`: forecast day, "is tomorrow", freshness label, or scenario label;
- `technical`: row / col, cell centre, S, Ia, R, R − Ia, Q, I2 blocks (mean / max Q, % with runoff, valid cells, coverage), data status, rules;
- `geometry`: query point + outline of its 100 m cell.

**Data / functions:** S, FHI, forecast or scenario R and Q; `resolve_location`, `cell_report` = `src.schools.i1_values` + `neighbourhood_stats` + `src.screening.runoff_status` (the Step 5.1 / T13 code).
**Errors:** `invalid_input` (also a governorate given as a point), `ambiguous_place`, `unknown_place`, `outside_coverage`, `no_data`, `no_forecast`, `data_unavailable`.
**Limitations:** `static_vs_forecast`, `no_routing`, `no_drainage`, `dry_soil_S`, `not_validated`, `cell_100m` + forecast (`rain_9km`, `no_intensity`, `single_run`, `archived_forecast`) or `scenario_hypothetical` + `school_point` / `named_points`.
**Validation:** NBL-1145 = QGIS §5.1 (cell 365/356, FHI 6.99 class 5, S 90, Ia 18, R 0.9 mm on 12 Dec, Q 25.289 mm at 80 mm); all 323 schools of the Step 5.1 tables reproduced.

**Examples:** "هل يتوقع جريان عند مدرسة NBL-1145 غدًا؟" / "Is runoff expected at school NBL-1145 tomorrow?". Asked on 11 Dec (forecast for 12 Dec):

```json
{"ok": true, "tool": "point_query",
 "simple": {"governorate_en": "Nablus",
  "rain_source": {"mode": "forecast", "forecast_day": "2026-12-12", "is_tomorrow": true, "label_en": "current forecast for tomorrow (2026-12-12)"},
  "static_susceptibility": {"fhi_class": 5, "class_en": "Very high", "class_ar": "مرتفعة جدًا", "fhi": 6.99},
  "modelled_runoff": {"status": "no_modelled_runoff",
   "status_en": "No runoff computed within 500 m (not a guarantee of safety)",
   "explanation_en": "No runoff is computed in this cell or within 500 m. This does NOT guarantee safety: water from upslope, wadis or streets and blocked drains are not modelled.",
   "rain_mm": 0.9, "soil_holds_first_mm": 18.0, "runoff_mm": 0.0}}}
```

Asked on 14 Dec, when no run for 15 Dec exists: `no_forecast` with "The latest available forecast is for 2026-12-13 (ARCHIVED forecast for 2026-12-13 (not current))".

**Website:** a card with two clearly separate parts ("susceptibility of the place" / "modelled runoff for tomorrow"), the freshness label, and the cell drawn on the map.

### 3.4 `runoff_scenario`

**Purpose / why:** runoff over an area for tomorrow or for "what if 80 mm falls?". **Requirement:** M2f (1), M2g, M4, G1, R-T.

**Inputs:** `area` (§2.3), rain arguments (§2.4), `school_distance_m` (optional, 0–5,000 m, G1), `include_runoff_cells` (bool, map of cells with Q > 0, size-limited).
**Output:** `simple`: area summary, rain source, % of the area with runoff, area with runoff (km², dunums), mean rain, mean / max runoff, volume (m³), message; `schools.within / beyond` if requested. `technical.summary` = `src.runoff.runoff_summary` (valid cells, cells with runoff, cells where R > Ia, min Ia, max R − Ia, means, maxima, volume, runoff ratio) + exact means.
**Volume:** 1 mm of runoff on one 100 m cell = 10 m³.
**Errors:** area errors, rain errors, `no_data`, `too_large`.
**Validation:** Nablus mean Q 0.85 / 6.566 / 13.10 mm at 50 / 80 / 100 mm (QGIS §6); archived 12 Dec R max 2.7, mean 1.174 mm.

**Examples:** "كم من محافظة نابلس ينتج جريانًا إذا هطل 80 مم؟" / "How much of Nablus Governorate produces runoff with 80 mm?" → 100 %, 605.07 km², mean 6.57 mm, ≈ 3,973,143 m³. With 10 mm: "No runoff is computed anywhere … the smallest Ia here is 18 mm. This does not guarantee that no flooding can happen."

**Website:** summary card + optional runoff-cell layer; within / beyond school table.

### 3.5 `area_by_class`

**Purpose / why:** "how much of this area is very highly susceptible?" (areas and %), optionally near schools. **Requirement:** M2f (1, 4), M2g, M4, Q2–Q4 / Q15 / Q17 of the brief, G1, G2.

**Inputs:** `area`, `school_distance_m` (optional), `include_geometry` (bool, class polygons).
**Output:** per class 1–5: cells, km², dunums, % of the valid area; NoData cells; message ("largest share … % in High or Very high … not a flood on a given day"); within / beyond tables; class polygons (EPSG:4326).
**Limits:** class map ≤ 50,000 vertices (Nablus ≈ 24,500; whole West Bank ≈ 222,000 → `too_large`).
**Validation:** Nablus 0 / 1,505 / 14,380 / 34,777 / 9,845 cells; West Bank 43,425 / 84,800 / 158,312 / 205,640 / 69,849 (QGIS §2, §7); class polygons cover exactly the counted cells.

**Examples:** "ما نسبة المساحة عالية القابلية للفيضان في نابلس؟" / "What share of Nablus is highly susceptible?" → High 57.48 %, Very high 16.27 %; 73.75 % High or Very high. "… within 500 m of schools?" → `school_distance_m=500`.

**Website:** class map (5 colours, legend from `class_en/ar`), table; within / beyond comparison.

### 3.6 `schools_near`

**Purpose / why:** "which schools are near here and what do the data say for each?" — the school-focused question of the project. **Requirement:** M2e, M4 (nearby schools), Q8 of the brief; supports I1 / I2 for groups of schools.

**Inputs:** `location`, `radius_m` (required, 0–20,000 m), `rain_mode` (`forecast` / `scenario` / `none`) + rain arguments, `limit` (1–100, default 20).
**Output:** `simple.schools[]` nearest first: id, Arabic name (null if the source has Latin text there), English name, locality, directorate, authority, distance (m), FHI class, and with rain: runoff status, rain, runoff, % of cells with runoff within 500 m; `simple.group`: schools found / shown, counts per class and per status (counts only); `technical.schools[]`: full I1 / I2 per school; `geometry`: query point, search circle (display only), school points.
**Distance:** straight line, school MoE point to the query point, EPSG:28191 metres; included when ≤ radius.
**Errors:** `invalid_input`, `needs_radius`, `ambiguous_place`, `unknown_place`, `no_results` (with "the school layer covers Nablus Governorate only" outside Nablus), `no_forecast`.
**Validation:** selection = an independent geopandas distance selection; values = Step 5.1 table.

**Examples:** "ما المدارس ضمن 500 م من مدرسة NBL-1145؟" / "Which schools are within 500 m of NBL-1145?" → 12 schools; with 80 mm all 12 `runoff_at_school`; classes: 11 Very high, 1 High.

**Website:** school list (table), school points coloured by class or status, group counts.

---

## 4. Tests

| File | Tests | What |
| --- | --- | --- |
| `tests/test_mcp_data.py` | 24 | result format, glossary, static layers, forecast discovery / selection / pointer / cache, rain context |
| `tests/test_mcp_search.py` | 58 | normalisation, matching rules, `search_places`, schools without PCBS code |
| `tests/test_mcp_areas.py` | 39 | area descriptors, `resolve_study_area` |
| `tests/test_mcp_point.py` | 27 | `point_query`, Step 5.1 tables |
| `tests/test_mcp_area_tools.py` | 30 | `runoff_scenario`, `area_by_class`, G1, G2 |
| `tests/test_mcp_schools.py` | 10 | `schools_near` |
| `tests/test_mcp_server.py` | 5 | all six tools through a real MCP client, in-process and over stdio |

Tests that need data are marked `data` and skip on a machine without the rasters or the gazetteer.
