# Requirements traceability matrix

**Created:** 2026-12-14 (Asia/Hebron) · **Approved by Zaina:** 2026-12-14 (revised plan, decisions G1, G2, geographic search, settlements, Step 8.2)
**Sources:** the course brief `docs/course/Palestine_GIS_MCP_RAG_PCBS_Project_EN.pdf` ("the brief"), `docs/course/Integrated_GIS_Planning_Questions_EN.pdf` ("the integrated questions"), `docs/PLAN.md` (M1–M9), `docs/TEAM_DECISIONS_2026-12-11.md`, `docs/METHODOLOGY.md`, `docs/PROGRESS_REVIEW.md`, `docs/QGIS_VALIDATION.md`, `src/`.

**How to read this file**
- **Type:** **M** = mandatory (brief: implementation requirements, acceptance testing, deliverables) · **R** = required in practice (the acceptance tests check it) · **I** = illustrative example from the Ramallah land-use pilot · **O** = optional.
- **Status:** ✅ done · ◐ partly done · ☐ not started. ⚠ = the adaptation is uncertain and is explained in the gap table.
- **Owner:** Z = Zaina, B = Basmala.
- The status column is updated at the end of each phase (last update: see the bottom of the file).

## 0. Current status (18 December 2026, night; branch at `4d5bc46`; the manual QGIS check was recorded afterwards)

**This section is the current one.** Sections 1 to 5 keep the plan and the history of 14 to 17 December; where a status there differs, section 0 is right.
**Status:** ✅ done and verified · ◐ partly done · ☐ not done. **Verified by** names what was run, not what is planned.

**Template and project.** The brief is a general template: its pilot is land use in Ramallah. Our project is school flood screening in Nablus. `docs/TEAM_DECISIONS_2026-12-11.md` records that the professor suggested this project, that the Ramallah questions are examples only, and that **all technical requirements of the brief still apply** to our domain. So each item is read in two parts:

| Kind | Meaning | Where |
| --- | --- | --- |
| Applicable requirement | the technical function: GIS tools, MCP, RAG with page citations, PCBS, spatial analysis, acceptance test, deliverables | 0.1 |
| Template example | a dataset or use case named for the Ramallah pilot | 0.4 |
| Scope limitation | a template example that we do not cover, stated openly | 0.4 |
| Unresolved requirement | an applicable requirement that is not finished | 0.5 |

We have **no written statement** that the professor formally removed any sentence of the brief. The reading above rests on the recorded team decision.

### 0.1 Mandatory

| ID | Requirement of the brief | Implementation | Verified by | Status | Gap |
| --- | --- | --- | --- | --- | --- |
| 1a | Layer catalogue: name, source, coverage, fields, date, query capability | `catalogue/layers.yaml`, tools `list_layers`, `describe_layer` | `tests/test_catalogue.py` and the server run of 18 Dec | ✅ | none |
| 1b | Planning documents indexed with municipality, plan and page per passage | 10 documents, 253 passages with document and page (PDF) or section (project files) | checksums of the installed index, 18 Dec; page checks by phrase (Basmala, 16 Dec; repeated 19 Dec for all 224 PDF passages, including the 3 documents added on 17 Dec: 221 by phrase, 3 Arabic ones by the printed page number; the 29 passages of project files carry a section) | ✅ | function complete for our domain (document and page). Municipal plans: template example, see 0.4 |
| 2a | Read-only MCP server | `mcp_server/`, 13 tools | 18 Dec: real server over stdio, 13 tools, all 13 marked read-only | ✅ | none |
| 2b | Tools: layers, study area, point, distance, intersection, area, aggregation, documents | `resolve_study_area`, `search_places`, `point_query`, `schools_near`, `schools_in_area`, `area_by_class`, `runoff_scenario`, `aggregate`, `search_documents`, others | tool tests; 11 spatial references equal in QGIS and in a separate Python calculation (18 Dec) | ✅ | none |
| 2c | Structured results with units, sources, geometry | common result format, `docs/MCP_TOOLS.md` | format tests for every tool | ✅ | none |
| 3a | Arabic interface: chat, map, table; written questions and map selections | `app/` (Streamlit, Leaflet) with the real assistant | interface tests; live run 18 Dec | ✅ | none |
| 3b | Short answer, interactive map, table when requested | H9 answer: text, layers, table, sources, limits | every assistant answer in the tests passes the contract check | ✅ | none |
| 3c | One focused question when place or distance is unclear | `ambiguous_place`, `needs_radius` become one question with buttons | `tests/test_assistant_agent.py` | ✅ | none |
| 4 | Start set: lookup, areas and %, nearby schools, areas beyond a school buffer, explanations | FHI and runoff instead of land use; `area_by_class` within and beyond X m; explanations with citations | tool and assistant tests | ✅ | scope: no land-use layer |
| 5a | PCBS tool: indicator, geography, period; value, unit, link, type | `pcbs_indicator`, 8 indicators, 8,221 values | source comparison; server run 18 Dec | ✅ | function complete. Age, housing and enrolment tables: template examples, see 0.4 |
| 5b | Match by code or verified crosswalk; flag incompatible geography | `crosswalk_geography.csv`; `incompatible_geography` | PCBS tests; the database refuses unpublished levels | ✅ | none |
| 6a | 20 to 30 Arabic test questions: direct, follow-up, incomplete data | 30 questions with references, `tests/acceptance/` | spatial references calculated in QGIS and Python; Q09 and Q16 also by hand in QGIS (Zaina, 18 Dec, `docs/QGIS_VALIDATION.md` section 10) | ✅ | public, so not a blind evaluation |
| 6b | Compare with QGIS, check citations and PCBS values, measure tool choice, accuracy and clarity | references ready | **not run with the assistant** | ☐ | runs after the freeze |
| 6c | Four special cases: outside coverage, nothing found, service unavailable, no matching passage | codes `outside_coverage`, `no_results`, `data_unavailable`, unanswered-document rule | unit and tool tests | ◐ | not yet in an acceptance run |
| 6d | Suitable coordinate system, units stated | EPSG:28191, units in every result | QGIS validation | ✅ | none |
| D1 | Deliverable: server and tool source | `mcp_server/`, `src/` | full test run 18 Dec | ✅ | none |
| D2 | Deliverable: document index | `scripts/build_rag_index.py`, `rag/index/` | checksums 18 Dec | ✅ | index files are not in Git; hand them over as a package |
| D3 | Deliverable: PCBS import and crosswalk | `scripts/import_pcbs.py`, `src/pcbs.py` | source comparison | ✅ | data files are not in Git; hand them over as a package |
| D4 | Deliverable: working prototype | `app/`, `assistant/` | live run | ✅ | none |
| D5 | Deliverable: setup guide with data sources | `README.md`, `docs/SETUP_GUIDE.md`, `docs/DATA_SOURCES.md` | drafts of 18 Dec | ◐ | Zaina's review; not tried on a clean computer |
| D6 | Deliverable: test set with results | `tests/acceptance/` | none yet | ☐ | results and report are missing |
| R1 | Reporting rule: PCBS at published geography and date; totals beside buffer results | PCBS tool, separate columns, no division | PCBS tests | ✅ | none |
| R2 | Credit OpenStreetMap; dated extract; one facility per school | credit in map and footer; extract of 2 Dec; 231 schools without duplicates | code review 18 Dec | ✅ | OSM schools serve only for comparison |
| R3 | Follow-ups keep area, distance and layers | `assistant/state.py` | assistant tests | ✅ | none |

### 0.2 Required by the professor orally, or by the team

| Requirement | Implementation | Verified by | Status |
| --- | --- | --- | --- |
| Local language model with Ollama (oral, 16 Dec) | Qwen3.5-4B; other hosts and cloud models refused | unit tests; live run | ✅ |
| S per cell, constant in time, no averages (P1 to P3) | `src/runoff.py` | QGIS: 563,470 cells equal | ✅ |
| Forecast for tomorrow, renewed by itself | hourly Windows task | ran again after the laptop was switched on, 18 Dec | ✅ |
| PostGIS (team decision, **not in the brief**) | schema `sfr`; three school tools | server run 18 Dec without fallback, and with the database unreachable | ✅ |
| PCBS in PostgreSQL (team decision) | `mcp_server/pcbs_store.py`, own switch, CSV as named fallback | 8,221 values and 12 whole answers equal to the CSV; live run 18 Dec without fallback | ✅ |
| pgvector (team decision, **not in the brief**) | pgvector 1.0.0, schema `rag`, own switch, files as named fallback | Zaina's laptop, 18 Dec: 1,223 vectors of 384 values equal to the files bit for bit; same answers for 79 of 79 questions; 7 database tests; real server and live run without fallback. Basmala reports the same check on her laptop | ✅ |

### 0.3 Not supported scientifically, so not claimed

| Point | Why | What is said instead |
| --- | --- | --- |
| Exposure in older texts (`docs/METHODOLOGY.md`, `docs/PLAN.md`, T10) | no exposure is calculated | the interface and README now say "سيل: flood screening for Nablus schools" (Basmala, 18 Dec). The indexed documents keep the old wording so that the index stays valid |
| Whether a flood will or will not happen | runoff is calculated, floods are not | the fixed sentence that the system cannot establish it, then the modelled result |
| Whether a school is safe, whether water reaches it, whether it should close | no routing, no depth, not our decision | a fixed sentence for each, then the results (`assistant/safeguard.py`) |
| Any flood probability, flood depth or flood risk level | not modelled and not validated | susceptibility class and modelled runoff, apart |
| Model quality on new questions | 53 development questions were used for corrections | stated as development results only |
| MiniLM better than other models | small sample: 47 answerable questions, 24 of them Arabic | practical engineering decision |

### 0.4 Template examples and scope limitations

These are not missing features of a flood screening system. They are listed so that nobody has to discover them.

| Item of the brief | Decision |
| --- | --- |
| Municipal planning documents (brief: "index planning documents with the municipality, plan, and page") | template example. Our collection is 10 flood, hydrology and school-safety documents, cited with document and page. No municipal plan is included |
| Parcels, road corridors, road lengths, building footprints, clinics, parks, walking routes | not implemented: no data in our scope, or marked as an extension in the brief |
| Neighbourhood summaries | PCBS locality polygons are used; there are no neighbourhood boundaries |
| Census age and housing tables, student enrolment (brief: "start with ..."; questions 23, 24, 26) | template examples: they do not enter flood screening. Not imported; the tool says that the indicator is not available. Population (2017 census, projections 2017 to 2026) and numbers of schools are imported |
| GeoMOLG services | school layer needs a token; not used (T6) |
| The six integrated questions | template examples; answered as domain equivalents, without land use and plan provisions |

### 0.5 Unresolved requirements

| Requirement | What is open | Who |
| --- | --- | --- |
| 6b, 6c, D6 | the acceptance test with the final assistant, its four special cases and its report | after the freeze |
| D5 | setup guide tried on a clean computer; Zaina's review | Zaina |

**Closed on 18 December:** the manual QGIS check of Q09 and Q16. Both confirmed; the definitions stay as approved and the uncertainty at the edges is recorded (`docs/QGIS_VALIDATION.md`, section 10).

## 1. Core system (brief: overview, implementation requirements 1–5)

| ID | Requirement (brief, shortened) | Our adaptation | Status | Owner | Stage | Component | Acceptance / evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| M2a | Read-only MCP server | Read-only server that wraps the validated `src/` functions; tools never write data | ✅ 13 tools, read-only: Part A 14 Dec, Part B 15 Dec (real client in-process + stdio, Inspector CLI; graphical Inspector not opened) | Z | 8.1 A/B | `mcp_server/`, `docs/MCP_PART_B.md` | tools callable through a real MCP client and in MCP Inspector |
| M2b | Tools for layer discovery | `list_layers`, `describe_layer` over the catalogue | ✅ 15 Dec (15 layers incl. gazetteer; local availability; forecast runs with freshness) | Z (tool), B (catalogue) | 7.2 → 8.1 B | catalogue + 2 tools | every layer a tool uses is listed with source, coverage, fields, date, CRS, licence |
| M2c | Study-area selection by place name, point, drawn boundary | `search_places` (local gazetteer) + `resolve_study_area` | ✅ (14 Dec) | Z | 8.1 A | `mcp_server/gazetteer.py`, `areas.py` | Arabic/English names, points and polygons resolve; ambiguous → candidates; outside coverage → flagged; a named point is never turned into an area without an explicit radius |
| M2d | Point / feature queries | `point_query` (any cell); `school_profile` (one school, Part B) | ✅ `point_query` (14 Dec); `school_profile` (15 Dec, two-part card T13) | Z | A / B | tools | NBL-1145 values = QGIS §3/§4/§8 |
| M2e | Distance searches | `schools_near`: straight-line distances in EPSG:28191 | ✅ (14 Dec) | Z | A | tool | distances ± 1 m against an independent calculation |
| M2f | Polygon intersections | (1) FHI / runoff cells inside a study area (`area_by_class`); (2) schools inside an area (`schools_in_area`, Part B); (3) governorates touched by an area (`resolve_study_area`); (4) area within / beyond X m of schools (G1, `area_by_class`) | ✅ (1) (3) (4) 14 Dec; (2) `schools_in_area` 15 Dec | Z | A (1, 3, 4) / B (2) | tools | Nablus 60,507 cells = QGIS §7; school counts = QGIS select by location |
| M2g | Area calculation | m², dunums, km², % of the area with data, area without data / outside the grid | ✅ (14 Dec; denominators named and area outside the grid added 15 Dec, F05) | Z | A | `area_by_class`, `runoff_scenario`, `resolve_study_area` | Nablus class cells 0 / 1,505 / 14,380 / 34,777 / 9,845; edge square 9 km² drawn, 4.98 km² outside the grid |
| M2h | Aggregation | group schools by directorate, FHI class, `runoff_status`; by locality only where a locality code exists (⚠ G4) | ✅ 15 Dec (`group_by` fhi_class / runoff_status / directorate / authority / locality = PCBS polygon) | Z | B | `aggregate` | counts = screening table; classes 189 / 100 / 33 / 1 (tested) |
| M2i | Document retrieval | `search_documents` (RAG) | ✅ 15 Dec (citations; no-match → `no_results`); model cache resolved explicitly, offline in the stdio subprocess (AUD2-F01, 15 Dec) | B (index), Z (tool) | 7.1 → B | `src/rag.py` | right document and page in the top 3 for 8 of 10 test questions |
| M2j | Structured results with units, sources, geometries | one response format: `simple` + `technical` blocks, units, field descriptions (English + Arabic), sources, CRS, forecast freshness, limitations, disclaimer, GeoJSON (WGS84) | ✅ for the 6 Part A tools | Z | A (defined), all tools | `mcp_server/responses.py`, `glossary.py` | a test checks the format of every tool result |
| M1a | Layer catalogue (name, source, coverage, fields, version/date, query capability) | `catalogue/layers.yaml` | ☐ | B | 7.2 | YAML | loads in a test; covers all layers |
| M1b | Documents indexed with document and page per passage | RAG passages carry document, page, section | ☐ | B | 7.1 | index | page numbers checked against the PDFs |
| M3a | Arabic chat-and-map interface | Streamlit, right-to-left Arabic, Leaflet map | ☐ | B | 9.2 | `app/` | runs; Arabic layout |
| M3b | Written queries **and** map selections | type a place (local autocomplete from `search_places`), click a point, draw a polygon | ☐ (tool side ready in Part A) | B (UI), Z (agent, tools) | 8.1 A, 9.1–9.2 | UI + tools | the selection reaches the tools |
| M3c | Short answer + interactive map + table when requested | agent returns `{text, layers, table, trace}` (H9 contract) | ☐ | Z / B | 9.x | agent, UI | all three parts shown |
| M3d | Ask a focused question when the place or distance method is ambiguous | tools return `ambiguous_place` (with candidates), `needs_radius`, `invalid_input`; the agent turns them into one question | ◐ tool signals ✅ (14 Dec); agent ☐ | Z | A (signals), 9.1 (asking) | tools, agent | acceptance cases pass |
| M4 | Start-set capabilities (land-use lookup, areas and %, nearby schools, areas beyond a school buffer, explaining designations) | FHI + runoff at a point; class areas and %; schools near a site; FHI / runoff area within / beyond X m of schools (G1); explaining classes and methods with citations (RAG) | ◐ tools ✅; explanations with citations (RAG) ☐ | Z / B | A, B, 7.1 | tools | each capability covered by at least one acceptance query |
| M5 | PCBS indicator tool (indicator, geography, period → value, unit, link, data type; match by code or verified crosswalk; flag incompatible geographies) | tidy PCBS table + `crosswalk_geography.csv`; returns published geography and period; drawn areas → "published at governorate / locality level"; governorate enrolment is **never distributed among schools** | ✅ 15 Dec (`pcbs_indicator`; `incompatible_geography`; official PCBS citations) | B (data), Z (tool) | 6.1 → 8.1 B | `src/pcbs.py`, `pcbs_indicator` | 5 values checked against PCBS; incompatible-geography test |
| M6 | RAG over a small document collection with document and page citations | Shadeed 2010 / 2019 / 2023, NRCS NEH 630 Ch. 10, methodology; school flood-safety guidance if an authoritative document is found (⚠ G9) | ☐ | B | 7.1 | `rag/` | citations verified; off-topic → "no matching passage" |
| M9 | OSM: dated extract, credit in the interface, one facility per school | OSM snapshot of 2 Dec, de-duplicated (231 schools), comparison only (T6) | ✅ data, ☐ credit | B | 9.2 | UI footer | credit visible |
| R-F | Follow-ups keep study area, distance, layers | stateless tools echo their normalised inputs (`query` block); the agent keeps the context | ◐ echo ✅ (`area_normalized`, `location_normalized`); agent ☐ | Z | A, 9.1 | agent state | "change to 800 m" re-runs with the same area |
| R-D | One pilot area; confirm access, coverage, fields, version and reuse before use | Nablus Governorate; every layer in `DATA_SOURCES.md` | ✅ | Both | done | docs | ✅ |
| R-G | Report published geography, period, units, data type; explain when a smaller area needs finer data; show totals beside buffer results | PCBS tool and agent rules | ☐ | B / Z | 6.1, 9.1 | PCBS tool, prompts | PCBS acceptance queries |
| R-C | Suitable CRS for distances and areas; state the units | EPSG:28191 everywhere; units in every result | ✅ (core and Part A tools) | Z | A | everywhere | QGIS-matched values |
| R-T | Forecast must be tomorrow's, updated automatically (team requirement, 14 Dec) | Part A: forecast pointer, run discovery, freshness, cache reload, archived/missing handling; shared R / Q bundle validator (15 Dec, F01); Step 8.2: automatic `refresh()` | ✅ Part A (pointer, discovery, freshness, cache reload, archived / missing; R and Q of different days or runs refused, 15 Dec); 8.2 `refresh()` ✅ 15 Dec (staging, checks, cache, lock; real refresh published the 16 Dec forecast on 15 Dec); stabilization 15 Dec: completion manifest = commit point, rollback + quarantine recovery, mandatory provenance `bundle_schema 2`, pointer contract, freshness facts (model run, published time, age, provider check, last refresh) ✅; scheduling on a machine ☐ (proposal ready, not installed) | Z | A (prepared), 8.2 | `mcp_server/data.py`, `src/refresh.py`, `scripts/refresh_forecast.py` | an archived forecast is never returned as tomorrow's |
| R-U | Usable by non-technical users (team requirement, 13–14 Dec) | `simple` / `technical` blocks, bilingual glossary, plain field descriptions, consistent errors | ◐ tools ✅ (simple / technical, glossary, bilingual errors); UI ☐ | Z (tools), B (UI) | A, 9.x | `responses.py`, `glossary.py` | acceptance rubric "limitation clarity" |

## 2. Acceptance testing and deliverables

| ID | Requirement | Adaptation | Status | Owner | Stage | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| M7a | 20–30 Arabic queries: direct, follow-up, incomplete data | 25–30 queries in the categories of §4 | ◐ 30 queries + references ✅ (16 Dec, Basmala); QGIS confirmation ✅ (17 Dec by script; Q09 and Q16 by hand, Zaina, 18 Dec) | B (queries, PCBS, citations), Z (spatial) | 10.1 | `tests/acceptance/queries_ar.csv` |
| M7b | Compare features, areas, distances with QGIS references | QGIS project ✅ (13 Dec); reference exports ☐ | ◐ | Z | 10.1 | `tests/acceptance/reference/` |
| M7c | Verify citations; check PCBS lookups, joins, rates | page checks; PCBS values | ✅ 16 Dec: citation pages checked by phrase, PCBS values from the raw tables, join and rate (`tests/acceptance/reference/`) | B | 10.1 | checklist |
| M7d | Measure tool selection, spatial accuracy, citation accuracy, clarity of limitations | `run_acceptance.py` scores | ☐ | Both | 10.2 | `verification_results.csv`, `ACCEPTANCE_REPORT.md` |
| M7e | Mandatory edge cases: site outside coverage, search with no mapped results, unavailable data service, designation with no matching passage | point in Jericho/Gaza; nothing within the distance; Open-Meteo down → archived run labelled, never as tomorrow's; off-topic question | ◐ tool signals ✅ (`outside_coverage`, `no_results`, `no_forecast`); acceptance cases ☐ | Both | 10.x | 4 passing cases |
| M8-1 | MCP server and tool source | — | ✅ Part A + Part B (13 tools) | Z | 8.1 | repository + `docs/MCP_TOOLS.md` |
| M8-2 | RAG document index | — | ☐ | B | 7.1 | `rag/index/` |
| M8-3 | PCBS data import + geography crosswalk | — | ☐ | B | 6.1 | import script, `crosswalk_geography.csv` |
| M8-4 | Working chat-and-map prototype | — | ☐ | Z + B | 9.x | demo |
| M8-5 | Setup guide documenting data sources and inputs | README + `DATA_SOURCES.md` | ◐ | Z (+B) | 11.1 | README |
| M8-6 | Test set with verification results | — | ☐ | Both | 10.x | CSV + report |

## 3. Illustrative and optional items of the brief

| Brief item | Type | Our equivalent or decision |
| --- | --- | --- |
| Q1 land use at a point | I | `point_query` (FHI class + modelled runoff) |
| Q2–Q4 categories in a boundary; area and %; a site spanning several designations | I | `area_by_class` with class polygons for the map (G2) |
| Q5 three largest green-space polygons | I/O | largest connected patches of one class come with the G2 polygons (optional output) |
| Q6 parcels, Q7 road corridors, Q11–Q14 roads and buildings, Q13 routing, Q16 footprints | O | not in scope (no data; T15 excludes routing) → future work |
| Q8 schools within 500 m | I → core | `schools_near` |
| Q9–Q10 clinics, parks | O | not in scope |
| Q15 / Q17 areas beyond school buffers | I | G1 in `area_by_class` (within / beyond X m of schools) |
| Q18–Q19 meaning of a designation | I → core | meaning of an FHI class, the runoff method and limitations, with citations (RAG) |
| Q20 neighbourhood summary → zoom to features | I ⚠ | governorate → directorate → school list → school card (no neighbourhood boundaries; locality polygons only if the PCBS layer is verified, G5) |
| Q21–Q25 PCBS population, growth, age, housing, schools per 1,000 residents | I | locality projections for Nablus localities, enrolment by governorate; schools per 1,000 only for localities with a verified PCBS code (⚠ G4) |
| Q26 governorate enrolment + a separate school map | I → core | exactly this; the indicator describes the governorate as a whole |
| Integrated questions 1–6 (siting, walking, clinics, green space, housing, site comparison) | I | domain equivalents, e.g. "Very-high FHI schools in Nablus, tomorrow's modelled runoff, governorate enrolment (PCBS) and what the literature says (RAG)" |

## 4. Acceptance query categories (plan for 10.1)

direct ≈ 8 · follow-ups ≈ 5 ("change to 800 m", "in dunums", "the second school") · ambiguous places 2 · incomplete data / NoData 2 · outside coverage 1 · no mapped results 1 · service unavailable 1 · no matching document passage 1 · PCBS lookup / join / rate ≈ 3 · integrated GIS + PCBS + RAG ≈ 2 · scenario mode 1. Scores: tool selection, spatial accuracy (± 1 m, ± 0.5 %), citation accuracy, limitation clarity.

## 5. Gaps found on 14 Dec and how they are handled

| # | Gap | Decision (14 Dec) |
| --- | --- | --- |
| G1 | "Areas beyond a school buffer" (start-set item) had no equivalent | **Approved:** `area_by_class` reports FHI / runoff area within and beyond X m of schools; overlapping buffers are merged (each cell counted once); cell-centre rule kept |
| G2 | Maps need geometries, `area_by_class` returned only numbers | **Approved:** optional class polygons (dissolved cells) with a size limit |
| G3 | No geocoding / locality search | **Approved:** `search_places` in Part A, local-first, no online geocoder |
| G4 ⚠ | Aggregation by locality: 230 of 323 schools have no locality code; no locality boundaries | aggregate by directorate, FHI class, `runoff_status`; by locality only where coded or with verified PCBS polygons; no guessed assignment |
| G5 ⚠ | Summary → drill-down needs locality boundaries | depends on verifying the PCBS locality layer (Basmala); fallback governorate → directorate → schools |
| G6 | No automatic forecast refresh | **Approved:** Step 8.2 (essential); Part A prepares pointer, freshness, cache reload |
| G7 | School assessment card not specified | `school_profile` in Part B returns the two-part assessment (T13) |
| G8 | Comparison of schools / areas | agent calls the tools per item and builds a side-by-side table; never a combined score (T10) |
| G9 ⚠ | No school flood-safety document in the RAG corpus | Basmala adds one if an authoritative document is found; otherwise "no matching passage" |
| G10 | Simple / technical format, glossary, agent ↔ UI contract not written down | `docs/MCP_TOOLS.md` (Part A) |
| G11 | Course briefs not filed; plan counted 11 tools | briefs in `docs/course/`; 13 tools (with `search_places`; `list_layers` and `describe_layer` are two tools — "12" corrected 15 Dec, finding F10.10) |

## Status of Part A components (updated 2026-12-14, end of Part A)

| Gap / item | Status | Evidence |
| --- | --- | --- |
| G1 within / beyond X m of schools | ✅ in `area_by_class` **and** `runoff_scenario` | union = independent exact-circle method; within + beyond = whole (`tests/test_mcp_area_tools.py`) |
| G2 class polygons with a size limit | ✅ (50,000 vertices; whole West Bank → `too_large`) | polygons cover exactly the counted cells |
| G3 local geographic search | ✅ `search_places` (4,070 places) | `tests/test_mcp_search.py` |
| G6 forecast refresh | ✅ Part A preparation; `refresh()` (8.2) 15 Dec; transactional publication + recovery and freshness facts (stabilization, 15 Dec); scheduling ☐ (proposal `scripts/scheduling/install_refresh_task.ps1`, not installed) | `tests/test_mcp_data.py`, `tests/test_refresh.py`, `tests/test_pre_agent_stabilization.py`, `docs/FORECAST_REFRESH.md` |
| Pre-agent stabilization (15 Dec): AUD2-F01–F06, F12, F13 | ✅ implemented, verified and committed (`11d887a`); AUD2-F07–F10 documented for Basmala; 600 / 600 tests (provisioned environment) | `docs/PRE_AGENT_STABILIZATION.md` |
| Independent-audit follow-up (15 Dec): AUD2-F01 tests, AUD3-F01–F04, archived-run warning, AUD2-F11 | ✅ exact local day window, strict completion manifest, recovery of damaged published bundles, H9 `no_forecast` mapping, MCP client cache contract, setup guide; 656 / 656 tests (provisioned environment) | `docs/PRE_AGENT_STABILIZATION.md` §8, `docs/SETUP_GUIDE.md`, `tests/test_audit_followup.py` |
| G10 response format, glossary, contract | ✅ `docs/MCP_TOOLS.md` | — |
| G11 briefs filed, 13 tools | ✅ | `docs/course/`, `docs/PLAN.md` |
| Stage 4 corrections (15 Dec): F01–F07, F09, F10 | ✅ committed `d6399e0`; F08 ✅ completed 15 Dec (PCBS polygon locations; 416 / 422, Nablus 26 / 26) | `docs/MCP_PART_A_FIXES.md`, `docs/STAGE5_VALIDATION_2026-12-16.md`, `tests/test_forecast_bundle.py`, `tests/test_mcp_stage4_fixes.py`, `tests/test_gazetteer_f08.py` |
| B5 data verification + Stage 5 regression (15 Dec) | ✅ archive checksums, PCBS / RAG / GIS checks, 453 / 453 tests, real stdio server via MCP Inspector CLI (graphical Inspector not opened) | `docs/STAGE5_VALIDATION_2026-12-16.md` |
| G4, G7 | ✅ Part B 15 Dec (`aggregate` by PCBS locality polygon; `school_profile` card) | `docs/MCP_PART_B.md` |
| M3c, M3d agent side (16 Dec): H9 answers, one focused question | ✅ agent checked with Basmala's final contract; one rule of her checker open; her interface ☐ not connected | `docs/AGENT_ARCHITECTURE.md` §5.1, `tests/test_assistant_agent.py` |
| PostgreSQL / PostGIS (approved 16 Dec; supports M2 spatial queries, M4 nearby schools, M7b) | ✅ on Zaina's computer, 16 Dec: import, read-only roles, switch in 3 tools, equal to the files and to QGIS; 917 / 917 tests with each store. Basmala's computer ☐; PCBS tables empty until she agrees. Not named in the course brief | `docs/DATABASE.md` §8–9, `db/`, `tests/test_postgis.py` |
| Questions without a forecast (17 Dec; M2, M4, M3d) | ✅ spatial and susceptibility answers work without a forecast; the missing part is named; both stores | `docs/AGENT_ARCHITECTURE.md` §3.1, `tests/test_no_forecast.py` |
| Embedding model (17 Dec; M2i, M6) | ✅ decided: Multilingual MiniLM with the hybrid search, as a practical engineering decision; limitations disclosed | `docs/EMBEDDING_DECISION_2026-12-17.md`; raw results on Basmala's branch |
| Passages that do not support an answer (17 Dec; M7e "no matching passage") | ✅ statements need a sentence that says them; unanswered questions are marked; unchecked statements are withheld | `docs/AGENT_ARCHITECTURE.md` §3.2, `tests/test_unsupported_passages.py` |
| Memory of the complete application (17 Dec) | ✅ measured on Zaina's computer | `docs/STEP2_REPORT_2026-12-17.md` §4, `results/memory_2026-12-17/` |
| pgvector for the document search | ✅ 18 Dec: installed, loaded and checked (section 0.2) | `docs/PGVECTOR_INSTALL_PROCEDURE.md`, `db/schema_rag.sql`, `scripts/load_rag_pgvector.py`, `tests/test_rag_pgvector.py` |
| G5, G8, G9 | ☐ (Basmala / later) | — |

Details: `docs/MCP_PART_A_REVIEW.md` §14. Tests: 303 passed (14 Dec).
