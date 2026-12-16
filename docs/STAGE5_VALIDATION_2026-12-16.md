# B5 data verification, F08 completion and Stage 5 regression (15 Dec 2026)

> **Date note (pre-agent stabilization, 15 Dec):** the file name says 2026-12-16 by mistake. This work was done on **15 Dec 2026 local time** (commits 00:54–01:42, UTC+2); 16 Dec is the forecast target day. The file keeps its name because other documents link to it.

**Branch:** `integration-2026-12-15`, after the Stage 4 commit `d6399e0`. Authorised by Zaina ("Overnight Execution Authorization", 15 Dec). Branches `zaina`, `main`, `basmala` and `backup/zaina-partA-2026-12-15` were not touched. Basmala's UI commit `a524aaf` is not integrated.
**Scientific method unchanged:** no threshold, weight, probability, class break, formula or grid rule was changed. The only change that touches science-facing output is F08: some localities now have a point. The point is a location for distance and buffer queries only, never a hazard value.

---

## 1. B5 — Basmala's archive `school-flood-risk-data_H6-H7-H8.zip`

### 1.1 Archive integrity

| Check | Result |
| --- | --- |
| SHA-256 of the ZIP | `96a48e1888b5d99be10e71fd827c19217184529cf9ebfee183aedd7433fa107b` |
| `zipfile.testzip` | OK; 36 entries; 91,845,130 bytes uncompressed |
| Unsafe paths (absolute, `..`, drive letters) | none |
| `DATA_MANIFEST` | 34 rows; every size and SHA-256 re-computed independently and matching; no missing or extra file |
| Extraction | outside the project and outside OneDrive (`%USERPROFILE%\sfr-b5-2026-12-15\extract`) |

### 1.2 What was copied into the project

All copied files are git-ignored and were checked against the manifest SHA-256 after copying. Nothing was overwritten blindly.

**Copied (27 files, absent before):**
- `data/raw/pcbs/` (schools xlsx; hub: geojson, 2 json, `manifest.json`)
- `data/processed/pcbs/` (6 files)
- `rag/corpus/*.pdf` (4) and `rag/index/` (4)
- `data/raw/schools/hotosm_pse_education_facilities_osm.gpkg`
- `data/processed/nablus_governorate.gpkg`, `schools_nablus_clean.gpkg`, `schools_fhi_nablus.gpkg`
- the 4 `school_screening_nablus_*.gpkg`

**Identical:** 5 `schools_WB` files.

**Different, not replaced:**
- `rag/corpus/manifest.json`: line endings only.
- `data/processed/schools_primary_moe2015.gpkg`: same content (323 schools, EPSG:28191, same geometry, attributes and nulls); only the container bytes differ.

The previous gazetteer files were backed up before the rebuild (outside the project).

### 1.3 PCBS

**Provenance.** The PCBS Spatial Data Download Hub, 3 layers (item ids, owners and dates are in `data/raw/pcbs/hub/manifest.json`).
- Downloaded 2026-12-14.
- "Localities Palestine": data last edited 2023-09-05.
- **No licence is stated** on any item. We cite the layers for course use and do not redistribute them. We infer no permission to republish.

**Geometry and codes.**
- Raw: 619 features in EPSG:4326 (613 Polygon + 6 MultiPolygon); 0 invalid, empty or null.
- Processed `localities_pcbs.gpkg`: 613 MultiPolygon in EPSG:28191, 0 invalid.
- Codes: 0 duplicates; all 8 digits; no null names.
- Governorate prefixes 11xx / 12xx / 13xx (West Bank) and 24xx (Gaza): 16 governorates.

**Crosswalk.**
- `crosswalk_geography.csv`: 629 rows (16 governorates + 613 localities).
- MoE 6-digit `locid` = last 6 digits of the PCBS `LOCCODE`: 422 of 422 MoE codes match (`name_differs` 2).
- Independent check: 321 of the 324 GeoNames-linked locality points lie inside the PCBS polygon of the same code; the other 3 are less than 1 km outside.

**School → locality.**
- 230 schools assigned by polygon only (no MoE code).
- 92 agree with the MoE code.
- 1 disagrees: NBL-1071, flagged "review" in the file. It is not resolved here; it is a question for Basmala.

**Indicators at their published level only.**
- Census 2017: locality, 589 rows each for total, male and female.
- Estimates 2017–2026: locality, 5,390 rows.
- Schools by authority: country, region and governorate.
- Nothing is distributed down to a lower level.

**Reproducibility.** `scripts/import_pcbs.py` was re-run into a separate folder. Its log:
- indicators: 8,221 rows, 8 indicators;
- 613 polygons;
- MoE codes: 422 matched of 422;
- schools: 230 / 92 / 1.

Results:
- All 5 CSV outputs are content-identical to Basmala's.
- `localities_pcbs.gpkg`: attributes identical; geometries differ only by floating-point noise (largest symmetric difference 2.2 × 10⁻⁵ m²).
- **Gap found:** the script needs `openpyxl`, which was not in `requirements.txt`. Installed (`openpyxl==3.1.5`, `et_xmlfile==2.0.0`; dry run first, nothing upgraded) and now pinned. `pip check` is clean.

**Value checks (`results/pcbs_value_checks.csv`).**
- The three locality census values (Nablus city 156,906; An Nassariya 1,889; Beit Hasan 1,599) were cited from Wikipedia. They are now cited from the official PCBS layer `Population_Number_Localities_2017` (owner GEO_PCBS, item `fed5dc5470834b53876a569d3341f9b2`), where all three values were confirmed.
- That layer is also the source of our table. So the row now proves the import is faithful, not that two independent publications agree. The Wikipedia secondary citation is kept, and labelled as such, as the independent cross-check.
- The PCBS book (Preliminary Results 2017, book 2364) was not consulted on this machine.

### 1.4 RAG

**Corpus.**
- 7 documents: 4 PDFs plus 3 project documents (`METHODOLOGY`, `TEAM_DECISIONS_2026-12-11`, `DATA_SOURCES`).
- The PDFs are cited only, not redistributed (not in Git).

**Index.**
- 188 chunks.
- Embeddings (995, 384), float32, unit norm.
- The window → chunk owner array is monotone and covers chunks 0–187.
- Re-computing the windows gives the same owner array.

**Page citations** are all inside each PDF's page range:

| PDF | Pages | Cited |
| --- | --- | --- |
| Shadeed 2019 | 22 | 1–22 |
| Shadeed 2023 | 16 | 1–16 |
| FEMA | 396 | 151–239 (the excerpt in the manifest) |
| GADRRRES | 30 | 3–28 |

**Model compatibility.**
- `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (fastembed 0.9.1, 384 dimensions).
- Stored vs newly computed embeddings: cosine ≥ 0.999999.

**Retrieval.**
- Basmala's 10 benchmark questions: 10 of 10 have the expected source in the top 3.
- 4 off-topic questions: 4 of 4 return `no_matching_passage`.

**Rebuilt index** (separate folder; the original was left unchanged):
- 191 chunks instead of 188. The 163 PDF chunks are identical in text and page; their embeddings differ by at most 2.8 × 10⁻⁴.
- `DATA_SOURCES` gives 5 passages instead of 2, because the document grew after the index was built (commit `a1dc11a`). **The shipped index is slightly stale for the project documents.**
- The rebuilt index also scores 10 of 10 and 4 of 4.

**Limitations seen (not tuned; the thresholds are Basmala's calibration):**
- "What is the curve number method?" → no match (best 0.597 < 0.62).
- One question about Ia ranked a reference-list chunk first.

**Model cache.**
- User environment variable `FASTEMBED_CACHE_PATH=%LOCALAPPDATA%\fastembed_cache` (outside OneDrive); the model (≈ 241 MB) is downloaded there.
- On Windows without Developer Mode the Hugging Face cache cannot use symlinks. It still works, but in a degraded mode that uses more disk space.
- Set `HF_HUB_DISABLE_SYMLINKS_WARNING=1` to silence the warning.

### 1.5 GIS layers and catalogue

| Layer | Geometry | Features | CRS | Invalid / empty |
| --- | --- | --- | --- | --- |
| `hotosm_pse_education_facilities_osm.gpkg` | mixed (OSM) | 6,174 | EPSG:4326 | 0 / 0 |
| `nablus_governorate.gpkg` | Polygon | 1 (605.02 km² geometric) | EPSG:28191 | 0 / 0 |
| `schools_nablus_clean.gpkg` | Point | 231 | EPSG:28191 | 0 / 0 |
| `schools_fhi_nablus.gpkg` | Point | 231 | EPSG:28191 | 0 / 0 |
| `schools_primary_moe2015.gpkg` | Point | 323 | EPSG:28191 | 0 / 0 |

- **Screening GeoPackages** (layer `screening`; `TEST_uniform50`, `TEST_uniform80`, `TEST_uniform100`, `ecmwf_ifs_2026121106_for20261212`):
  - 323 rows, EPSG:28191, the same 31 columns as their CSV, **0 cell differences**;
  - the `run` field names the run; `window_local_date` is empty for scenarios and 2026-12-12 for the forecast.
- **Catalogue** (`catalogue/layers.yaml`): every fixed path exists. Four entries are path templates (`<run>`, forecast runs, screening, `rag/index/`), and their concrete files exist.
- **Scientific rasters:** not modified by this work. Last modified: `wb_fhi.tif` 2026-11-12, `wb_S.tif` 2026-12-02, `wb_fhi_class.tif` and `wb_Ia_0.2S.tif` 2026-12-12. Their values are checked in §3.2.

---

## 2. F08 — locality locations from the PCBS polygons (completed)

**Rule** (`scripts/build_gazetteer.py`, run with the PCBS files present):
- A MoE locality that the GeoNames rule cannot place gets a point only if three conditions hold:
  1. its code has a valid, non-empty PCBS polygon (joined by code, never by name);
  2. at least one of that locality's own MoE schools lies inside the polygon;
  3. the point is `polygon.representative_point()`: a point guaranteed to be inside the boundary. **It is not a settlement centre and not a verified coordinate.**
- Every locality row now says how it was placed:
  - `location_method` = `geonames_point` / `pcbs_polygon_representative_point` / empty;
  - `location_check` (e.g. "11 of 11 schools of this locality inside PCBS polygon 11151215");
  - `name_en_source`.
- No GeoNames and PCBS records were merged by similar name. No name or coordinate was invented. The Arabic name stays the MoE name (9 localities have none in the MoE list); the English name is the PCBS name.
- The polygons themselves are **not** used as analysis areas. That is a separate decision for Zaina.
- Without the PCBS files the builder falls back to the GeoNames-only result (tested).

**Result (98 localities unlocated by the GeoNames rule):**

| | Before | After |
| --- | --- | --- |
| West Bank (422 MoE localities) | 324 located (GeoNames) | **416 located**: 324 GeoNames + 92 PCBS; **6 not located** |
| outside Nablus (396) | 301 | 390 (89 of 95 newly located) |
| Nablus Governorate (26) | 23 | **26**: 23 GeoNames + 3 PCBS (حوارة / Huwwara, بيتا / Beita, زيتا جماعين / Zeita Jamma'in) |

The 98 were unlocated for these reasons: 83 had no Arabic name match, 9 had no name in the source, 4 had an ambiguous link and 2 had a name match too far away.

**The 6 still unlocated.** None of their own schools lies inside their polygon, so no point is given. This is honest, not a gap to hide.

| Code | Locality | Nearest school outside the polygon |
| --- | --- | --- |
| 100635 | مخيم طولكرم | 43 m |
| 10195 | عابا (الغربية) | 380 m |
| 201075 | عزبة الطبيب | 10,088 m |
| 301645 | مخيم سلواد | 1,928 m |
| 301830 | مخيم الأمعري | 33 m |
| 502680 | بيت عنون | 88 m |

These are mostly camps whose schools sit just outside the PCBS camp polygon.

**Documented quirk.** 19 of the located localities have some of their schools outside their polygon (e.g. الشواورة, one school 12 km away; إذنا, 5 km). The location is still inside the polygon; the school count is in `location_check`.

**Effects on the tools.**
- English "Beita" is now **ambiguous**: `loc:151215` Beita (PCBS) vs `gn:284361` Baytā at Taḩtā. Search counts: 2 exact, 15 candidates.
- Arabic بيتا resolves to `loc:151215`, which now has a point (a radius is still required).
- `search_places` shows `location_method`. For a PCBS point it says in both languages that the point is inside the boundary and is not the town centre.
- The sources are cited by prefix: `gn:` → GeoNames, `pcbs:` → PCBS localities.

**Tests:**
- New: `tests/test_gazetteer_f08.py` (8 tests).
- Updated: the "unlocated locality" examples now use بيت عنون (`loc:502680`) instead of بيتا (`test_mcp_areas.py`, `test_mcp_point.py`, `test_mcp_search.py`); `test_mcp_stage4_fixes.py` F09 "Beita" row is now (ambiguous, 2 exact, 15 candidates, 2 displayed).
- The rules being tested did not change; only the data did.

---

## 3. Stage 5 — regression and real-server validation

### 3.1 Test suite (`.venv`, Python 3.13, with Basmala's data present)

| Run | Collected | Passed | Failed | Skipped |
| --- | --- | --- | --- | --- |
| End of Stage 4 (15 Dec, without PCBS / RAG data) | 444 | 428 | 0 | 16 |
| `test_pcbs.py` + `test_rag.py` + `test_catalogue.py` | 41 | 41 | 0 | 0 |
| Full suite after F08 | 452 | **452** | 0 | **0** |
| Full suite after the run-id message fix (§3.3) | 453 | **453** | 0 | 0 |

The 10 PCBS and 6 RAG tests that were skipped in Stage 4 now run and pass. No test was weakened.

### 3.2 Reference values and archived runs (read-only)

**Bundles through the shared validator:**
- `TEST_uniform50/80/100`: valid (scenario).
- `ecmwf_ifs_2026121106_for20261212`: valid (forecast, 12 Dec).
- `ecmwf_ifs_2026121206_for20261213`: valid (forecast, 13 Dec).
- The pre-T11 run `…_from2026121115_24h`: **refused** (no local forecast day), as designed.

**Q re-computed from R and S** (`src/runoff.scs_runoff`):
- Same NoData pattern on all 6 runs.
- Largest difference 0 for the forecasts and ≤ 1.9 × 10⁻⁶ mm for the uniform scenarios (float32 storage).
- 563,470 valid cells.

**QGIS references:**
- `QGIS_Q80_diff.tif` max |diff| 0.
- `QGIS_Ia_diff.tif` max |diff| 3.1 × 10⁻⁶.
- School NBL-1145 at 80 mm: FHI 6.99 / class 5 / Q 25.289 mm (also through the real server, §3.3).

**The four screening tables:** reproduced by `screening_for_run` with the same columns and **0 cell differences**.

### 3.3 Real MCP stdio server through the MCP Inspector CLI

**Command:** `npx -y @modelcontextprotocol/inspector@2 --cli <.venv python> -m mcp_server.server --method tools/list | tools/call …`. Inspector v2 non-interactive; each call starts the real server over stdio.

**`tools/list`:** 6 tools, with their input schemas.

**`tools/call`:** 31 distinct cases (37 calls). The 6 reruns were 5 cases first sent with a wrong school id format (`sch:NBL-1145` instead of `sch:12111217`) and 1 sent with a file name as the run id. The protocol layer returned `isError: false` on every call; each tool error came back in our envelope (`ok: false` plus a code):

| Tool | Cases (result) |
| --- | --- |
| `search_places` | نابلس → ambiguous (governorate + city, 2 exact); بيت فوريك → resolved; Beita → ambiguous (2 exact); بيتا → resolved (PCBS point); بيت عنون → resolved, unlocated; "Xyzzyville" → `unknown_place`; empty → `invalid_input` |
| `resolve_study_area` | Nablus → 605.07 km²; name Beita → `ambiguous_place`; `loc:151215` + 1 km → 3.17 km²; unknown id → `unknown_place`; `loc:502680` → `data_unavailable`; type "circle" → `invalid_input`; Gaza point → `outside_coverage` |
| `point_query` | NBL-1145 at 80 mm → FHI 6.99, class 5; Gaza → `outside_coverage`; lat/lon + x/y → `invalid_input`; forecast for tomorrow → `no_forecast`; archived 12 Dec → ok (labelled archived); date 12 Dec + run id of 13 Dec → `invalid_input`; unknown run id → `no_forecast` |
| `runoff_scenario` | Nablus at 80 mm → ok (605.07 km²); −5 mm → `invalid_input`; Gaza → `outside_coverage` |
| `area_by_class` | Nablus → ok; Beita → `ambiguous_place`; EPSG:2039 → `invalid_input` |
| `schools_near` | `loc:151215` + 3 km → ok; locality without a radius → `needs_radius`; radius −1 → `invalid_input`; `loc:502680` → `data_unavailable` |

**Defect found and fixed.** For an unknown `run_id` given together with an existing date, the message said "No forecast is available for 2026-12-13 … the latest available forecast is for 2026-12-13", which is self-contradictory. The code (`no_forecast`) was right; the message named the date instead of the run id.
- Fixed in `mcp_server/data.py::rain_context`: the message now names the run id. Codes and logic are unchanged.
- New test: `test_mcp_data.py::test_unknown_run_id_message_names_the_run_id_not_the_date`.
- Note: a run id is the `run_id` in the metadata (e.g. `ecmwf_ifs_2026121206_req20261212T1220Z`), not the file name.

**Not done through the Inspector:**
- `internal_error` and `data_unavailable` for a missing dataset. Producing them would mean breaking or removing data files on the real server. They are covered through the real MCP client in `tests/test_mcp_stage4_fixes.py` (`test_f10_12_*`).
- **The graphical (web) Inspector was not opened.** Only the CLI mode was used.

---

## 4. Open items after this stage

1. NBL-1071, the one school whose polygon locality differs from its MoE code: Basmala to review.
2. Rebuilding the RAG index so the project documents are current: Basmala's decision. The original index was kept.
3. Whether PCBS locality polygons may be used as analysis areas: Zaina's decision. Not done.
4. PCBS licence: none stated. Ask PCBS before any publication.
5. The graphical Inspector is still to be opened by hand (steps in `MCP_TOOLS.md` §1).
