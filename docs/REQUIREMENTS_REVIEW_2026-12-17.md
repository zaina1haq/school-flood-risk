# Requirements review: what is done and what is missing

**Written for:** Zaina and Basmala, before the discussion on Sunday 20 December 2026.
**Checked:** 17 December 2026, the two course PDFs read again and compared with `integration-2026-12-15` (`096c8c9`) and `basmala` (`e7a4e48`).
**Detailed matrix with IDs:** `docs/REQUIREMENTS_TRACEABILITY.md`. Several of its status marks are out of date (last section here); where they differ, this file is newer.

The brief's Ramallah land-use topic is replaced by floods and schools in Nablus (confirmed in `docs/PLAN.md`: suggested by the professor). Each requirement is therefore judged by its equivalent in our topic.

## 1. Result

| Status | Number | Which |
| --- | --- | --- |
| ✅ Completed | 9 | rows 1 to 9 |
| ◐ Partly completed | 8 | rows 10 to 17 |
| ☐ Missing | 2 | rows 18 and 19 |

**The main gap is not a missing part, but that the parts do not yet run together:** the interface and the real agent are on different branches, and the complete system has never been tested.

## 2. Completed

| # | Requirement of the brief | Evidence |
| --- | --- | --- |
| 1 | Read-only MCP server with tools for layers, study area, point queries, distance, polygon intersection, area, aggregation, documents | 13 tools; 917 of 917 tests; answers have units, sources and geometries |
| 2 | Layer catalogue: name, source, coverage, fields, date, query capability | `catalogue/layers.yaml`, 15 layers |
| 3 | Study area by place name, point or drawn boundary | `search_places`, `resolve_study_area`; unclear names give a question back |
| 4 | Start set: point lookup, areas and percentages, nearby schools, areas beyond a school buffer | `point_query`, `area_by_class`, `schools_near`; checked against QGIS |
| 5 | Suitable coordinate system and units | EPSG:28191; QGIS gives the same values |
| 6 | PCBS tool: value, unit, link, data type; match by code; flag unsuitable geographies | `pcbs_indicator`, `crosswalk_geography.csv`, 8,221 values |
| 7 | RAG with document and page citations | 7 documents, 188 passages; weak points in row 14 |
| 8 | Dated OpenStreetMap extract, one facility per school | extract of 2 December, 231 schools, used for comparison |
| 9 | Pilot area with confirmed access, coverage and fields | Nablus; `docs/DATA_SOURCES.md` |

## 3. Partly completed

| # | Requirement | Done | Missing | Who |
| --- | --- | --- | --- | --- |
| 10 | **Arabic chat-and-map interface** with written questions and map selections | finished on branch `basmala`, with a test assistant; credit to OpenStreetMap is in it | connection to the real agent, one rule in the checker (H9-3), merge (one conflict in `docs/SETUP_GUIDE.md`) | both |
| 11 | **Short answer, map and table** | the agent returns all three | never seen together in the interface | both |
| 12 | **Focused question** when the place or distance is unclear | works in the agent | buttons in the interface not tested with the agent | both |
| 13 | **PCBS topics.** The brief says to start with locality projections and the 2017 **age and housing** tables, then add education | projections 2017 to 2026, census population by sex, schools by authority 2011 to 2025 | **age groups, housing and student enrolment are not imported.** Enrolment is the most relevant for us; the matrix wrongly suggests that it exists (row Q26) | Basmala |
| 14 | **Explanations with citations** | the right document is cited in every document question | by reading, only 10 of 16 cited answers are fully supported by the passage (development run of 17 December) | Zaina (agent), Basmala (retrieval) |
| 15 | **Follow-up questions keep place, distance and layers** | works, also when the first answer had no forecast (corrected 17 December) | to be shown in the interface | Zaina |
| 16 | **Setup guide** with data sources and inputs | `docs/SETUP_GUIDE.md` covers data, server, Ollama and PostGIS | section 8 is a placeholder (interface); `README.md` has only a title | both |
| 17 | **Test set:** 20 to 30 Arabic questions with references | Basmala's 30 questions; PCBS and citation references done; the 11 open QGIS references calculated on 17 December, all agree | Zaina's confirmation in the file, then the run | both |

## 4. Missing

| # | Requirement | Note |
| --- | --- | --- |
| 18 | **Acceptance test:** tool choice, spatial accuracy, citation accuracy, clarity of limitations | must wait for the connected, frozen system |
| 19 | **The four special cases** in the complete system: outside coverage, nothing found, service unavailable, no matching passage | the tools and the agent handle them; not yet shown in the acceptance test |

## 5. The six deliverables

| Deliverable | Status | To do |
| --- | --- | --- |
| MCP server and tool source | ✅ | – |
| RAG document index | ✅ built | **not in Git on purpose** (contains text of the documents). Decide how the professor gets it, for example a private ZIP |
| PCBS import and geography crosswalk | ✅ | the scripts are in Git, the data file and the crosswalk table are not: same decision |
| Working chat-and-map prototype | ◐ | row 10 |
| Setup guide | ◐ | row 16 |
| Test set with verification results | ◐ | rows 17 to 19 |

## 6. Optional, or beyond the brief

| Item | Status |
| --- | --- |
| Parcels, road corridors, routing, building footprints, clinics, parks | not planned: no data, or marked as an extension in the brief |
| The six "integrated questions" | written for land use. Our equivalent combines GIS, PCBS and documents in one question; it is part of the test sets |
| Summary by neighbourhood, then zoom | by locality and governorate; no neighbourhood boundaries exist |
| Forecast for tomorrow with automatic update | done (team requirement); the scheduled task is **not installed** |
| PostgreSQL / PostGIS | done on Zaina's computer; not asked for in the brief |
| pgvector | planned by the team, not installed, timing not decided; not asked for in the brief |
| Local model through Ollama | done (oral requirement of 16 December) |

## 7. Suggested order until Sunday

1. Agree on H9-3, merge, connect the interface to the agent.
2. ~~Fix the "no forecast" behaviour of the agent~~: done on 17 December, waits for review.
3. Freeze, then the 30 acceptance questions and the 12 blind questions (already prepared and approved by both, confidential until then).
4. README and section 8 of the setup guide; decide how the data and the index are handed over.
5. Student enrolment by governorate (row 13), then age and housing.
6. pgvector: timing not decided; it needs your approval for the compiler and Basmala's agreement on the tables.

## 8. Status marks to correct in the matrix

Not changed, for your review: M1a, M1b, M6, M8-2, M8-3 are ☐ but done; M3a and M3b are ☐ but exist on branch `basmala`; M7a and M7c are already updated on her branch; R-F and R-G are partly done in the agent; Q26 needs the note about enrolment.
