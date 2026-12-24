# Data dictionary: school layers and screening table

**CRS:** EPSG:28191 for every layer. How the layers were prepared: section "How the layers were prepared" at the end.

## Primary school layer

`data/processed/schools_primary_moe2015.gpkg`, layer `schools`, 323 points. Built in `notebooks/13_moe2015_schools.ipynb`.

| Column | Type | Meaning |
| --- | --- | --- |
| `school_id` | text | `NBL-1001` … `NBL-1323`. Never regenerated once shared. |
| `source` | text | `MOE2015` |
| `source_id` | text | MoE school code (`schid`, 8 digits) |
| `name`, `name_ar` | text | Name from the source's Arabic-name field, kept as given. For **229** schools (all in the Nablus education directorate, the same block that has no locality) the field is written in Latin letters and equals `name_en`; 1 more (NBL-1298, "روضة Step One") mixes Arabic and Latin. No official public list with the Arabic names was found; `results/school_names_review.csv` (`scripts/school_names_review.py`) lists 43 unofficial OSM Arabic names whose English names agree, not confirmed against the directorate's list and not used. The source field is never overwritten |
| `name_en` | text | English name as in the source; missing for 4 schools |
| `authority_inferred` | text | `government` / `UNRWA` / `private`, **inferred** (A5): code starting with 40 = UNRWA; "خاصة" or "خاصه" in the name = private; otherwise government |
| `locality_name`, `locality_code` | text | `locname` and `locid` from the source, present for 91 and 93 schools; empty = not in the source |
| `directorate` | text | Education directorate (Nablus, South Nablus, Salfit). Not the governorate. |
| `x`, `y` | float | Coordinates, metres |
| `row`, `col` | int | Master-grid cell that contains the school (`src.grid.cell_of`) = the I1 cell |

## School screening table

`results/school_screening_nablus_<run>.csv` and `data/processed/school_screening_nablus_<run>.gpkg` (layer `screening`), one row per school. Built in `notebooks/15_school_screening.ipynb` with `src/schools.py`.

Runs: `TEST_uniform50`, `TEST_uniform80`, `TEST_uniform100` (uniform rain on every cell: **scenarios, not forecasts**) and `ecmwf_ifs_<model run>_for<local date>` (forecast for one local day, T11).

**Schema.** 31 columns, in the order below; the list is `src.schools.SCREENING_COLUMNS` and a test fails if the table differs. No I3 columns (T15).

**Any new forecast:** `src.schools.screening_for_run(r_path, q_path)` builds the table from the R and Q rasters of a run (both must be on the master grid; Q's `R_source` must name the R file). The run name comes from the Q file name (`wb_Q_<run>.tif`, `TEST_wb_Q_<x>.tif` → `TEST_<x>`) and `window_local_date` from the Q (or R) `.json` sidecar. `write_screening(table, geometry)` writes the CSV and the GeoPackage. No code change is needed for a new run.

### Identity

`school_id`, `source_id`, `name_ar`, `name_en`, `authority_inferred`, `directorate`, `row`, `col`: as in the primary layer.

| Column | Type | Meaning |
| --- | --- | --- |
| `run` | text | Run name, e.g. `ecmwf_ifs_2026121106_for20261212` or `TEST_uniform80` |
| `window_local_date` | text | Forecast day in Asia/Hebron, `YYYY-MM-DD` (T11), from the run's metadata. **Empty for TEST scenarios** (they are not forecasts) |

### I1: the school's own 100 m cell

| Column | Unit | Meaning |
| --- | --- | --- |
| `R_mm` | mm | Rainfall of the run at the cell (forecast: the 9 km model value repeated on its 100 m cells, T8) |
| `S_mm` | mm | Retention S of the cell (`wb_S.tif`, as given, P1–P3) |
| `Ia_mm` | mm | Initial abstraction Ia = 0.2 S: the rain the cell absorbs before runoff starts (T12) |
| `Q_mm` | mm | Runoff generated in the cell: `scs_runoff(R, S)`; 0 when R ≤ Ia |
| `fhi` | index | Flood Hazard Index of the cell (Shadeed 2019), rounded to 2 decimals |
| `fhi_class`, `fhi_class_label` | 0–5 | FHI class by T2 (`classify_fhi`); 0 = No data |
| `data_status` | text | `ok`, or `nodata:` followed by the layers with NoData at the cell (T5: never filled) |

### I2: runoff generated within 250 m and 500 m

For each radius (`_250`, `_500`): the cells whose centre lies within the radius of the school cell's centre (A3): 21 and 81 cells. Nothing is routed, so this is runoff **generated within** the distance, not runoff reaching the school.

| Column | Unit | Meaning |
| --- | --- | --- |
| `Q_mean_<r>` | mm | Mean Q over the valid cells of the window |
| `Q_max_<r>` | mm | Highest Q in the window |
| `pct_runoff_<r>` | % | Share of the valid cells with Q > 0 |
| `n_valid_<r>` | cells | Valid cells in the window (of 21 or 81); cells outside the grid are not valid |
| `pct_valid_<r>` | % | 100 × `n_valid` / window size |
| `coverage_<r>` | text | A4 coverage: `ok` (≥ 80 % valid), `partial` (50–80 %), `insufficient` (< 50 %; the three statistics are then empty) |

### Forecast runoff status (T13)

| Column | Type | Meaning |
| --- | --- | --- |
| `runoff_status` | text | From `src.screening.runoff_status(Q_mm, pct_runoff_500, coverage_500)`, first match wins: school cell NoData → `insufficient_data`; Q > 0 at the school cell → `runoff_at_school`; 500 m coverage `insufficient` → `insufficient_data`; any valid cell within 500 m with Q > 0 → `runoff_nearby`; otherwise `no_modelled_runoff`. It **describes the model result**: it is not a warning, hazard level or risk class (T10). `no_modelled_runoff` is never "safe": answers add the not-a-guarantee sentence and the limitations |

Check: the counts reproduce an independent cross-check: 50 mm → 277 `runoff_at_school`, 44 `runoff_nearby`, 2 `no_modelled_runoff`; 80 and 100 mm → 323 `runoff_at_school`; 12 Dec forecast → 323 `no_modelled_runoff`.

### Not in the table (on purpose)

- No combined score, threshold, risk class or warning (T10). `runoff_status` is a description of the model result (T13), not a class of danger.
- No sort order column: sorting (T14) is done by the tools, by one named indicator.
- No I3 / upslope columns (T15: not implemented).

## Other outputs of notebook 15

| File | Content |
| --- | --- |
| `results/school_screening_summary.csv` | One row per run: forecast local day, R range at the schools, schools with Q > 0, schools with runoff within 500 m, I2 coverage, `runoff_status` counts, closest school to runoff onset |
| `results/school_i1_vs_i2_TEST_uniform50.csv` | I1 against I2 on the 50 mm scenario (the evidence for T3) |
| `results/school_screening_handcheck_TEST_uniform80.csv` | Five schools with their expected values, for the hand check in QGIS |

## PCBS indicators and geography crosswalk

Built by `scripts/import_pcbs.py` (after `scripts/download_pcbs_hub.py`) into `data/processed/pcbs/`. Queried with `src/pcbs.py` (`indicator`, `list_indicators`, `resolve_geography`, `school_locality`); tests `tests/test_pcbs.py`. Every value stays at the geography and period PCBS published it for: nothing is divided among schools, summed to another level or moved to a drawn area.

### `pcbs_indicators.csv` (long table, 8,221 rows)

| Column | Meaning |
| --- | --- |
| `indicator` | `schools_all_authorities`, `schools_government`, `schools_unrwa`, `schools_private` (country, region, governorate; 2011/2012–2024/2025); `population_census`, `population_census_males`, `population_census_females` (locality, 2017); `population_estimate` (locality, 2017–2026) |
| `indicator_label_en`, `indicator_label_ar` | Label for answers |
| `geography_level` | `country` (`PS`), `region` (`WB`, `GS`), `governorate` (PCBS 4-digit code, e.g. `1115` Nablus), `locality` (PCBS 8-digit code, e.g. `11151215` Beita) |
| `geography_code`, `geography_name_ar`, `geography_name_en` | As PCBS publishes them |
| `period` | Scholastic year `2024/2025`, or calendar year `2017` |
| `value`, `unit` | Number and unit (`schools`, `persons`). Empty value = `..` in the PCBS table (not available; the `note` says so). `-` in the table = 0 |
| `data_type` | `administrative` (school counts, MoEHE survey), `census` (2017), `projection` (estimates) |
| `source_title`, `source_url`, `accessed`, `note` | Where the value comes from; projections are rounded to whole persons; Jerusalem school counts exclude schools run by the Israeli municipality |

54 localities have no estimate in the PCBS layer: they get no `population_estimate` rows, and the tool answers "not published".

Two codes need a word:

- **`12410000` "Jerusalem J1" (القدس J1):** PCBS divides Jerusalem Governorate into J1, the part annexed by Israel in 1967, and J2, the rest, and its estimates layer publishes J1 as one row (10 values, 2017–2026). It is a statistical area, not a locality with a boundary: the PCBS localities layer has no polygon for it, so it has no crosswalk row. Kept as published; no school or map point can reach it. The database import lists it in `NO_POLYGON`.
- **`13503115` Khallet al Maiyya (Hebron):** the 2017 census layer gives males 1,076.649 and females 1,072.351 (both sexes 2,149). PCBS published the split with decimals; the values are kept exactly as published.

In PostGIS (`sfr.indicator`, `sfr.indicator_value`, filled with `load_postgis.py --pcbs`), all 8,221 values are identical to this file (exact comparison), and the 56 empty values are NULL.

### `crosswalk_geography.csv`

| Column | Meaning |
| --- | --- |
| `geography_level` | `governorate` (16) or `locality` (613) |
| `pcbs_code`, `pcbs_name_ar`, `pcbs_name_en` | PCBS code and names (governorates: names of the PCBS schools table) |
| `codab_pcode`, `codab_srcid`, `codab_name` | OCHA COD-AB governorate (`PSE.001.004`, `PS0115`); for a locality, its governorate |
| `parent_code` | Locality → its PCBS governorate code (first 4 digits of the locality code); governorate → `WB` / `GS` |
| `moe_locid`, `moe_locname` | MoE/UNICEF 2015 locality code and name(s) where the MoE file uses this locality |
| `match_method`, `note` | How the row was matched; PCBS notes (e.g. "includes ...") |

How the codes link (checked, no name guessing): PCBS governorate code = last 2 digits of COD-AB `adm2_srcid` = last 2 digits of PCBS `GOVCODE`; MoE `locid` = last 6 digits of the PCBS `LOCCODE` (all 422 MoE locality codes in the West Bank file match one PCBS locality; `moe_localities_westbank.csv`).

### Other files

| File | Content |
| --- | --- |
| `localities_pcbs.gpkg` (layer `localities`, EPSG:28191) | 613 PCBS locality polygons: `loc_code`, `gov_code`, `name_ar`, `name_en`, `notes_ar`, `area_km2` |
| `localities_pcbs_gazetteer.csv` | Same, without geometry, plus a point inside each polygon: `x`, `y` (EPSG:28191), `lon`, `lat`. For place-name search |
| `school_locality_nablus.csv` | The 323 schools → PCBS locality by point in polygon (`pcbs_loc_code`, names), with `moe_locid` / `moe_locname` and `method`: 92 "polygon and MoE code agree", 230 "polygon (no MoE code)", 1 "DISAGREE: review" (NBL-1071: MoE says Aqraba, the point lies in Alttawel and Tall al Khashaba next to it; both kept. Rule: al-Tawil for statistics and grouping by locality, Aqraba as the Ministry label only; see "NBL-1071" below) |
| `moe_localities_westbank.csv` | Every MoE 2015 locality code in the West Bank → PCBS locality (`match`, `name_differs`, `n_schools`) |
| `results/pcbs_value_checks.csv` | Values checked against PCBS publications |

## Document index (RAG) and layer catalogue

**Build:** `python scripts/download_rag_corpus.py` (PDFs listed in `rag/corpus/manifest.json` → `rag/corpus/`), then `python scripts/build_rag_index.py` (first run downloads the embedding model, about 240 MB). The PDFs and the index are not in Git (they contain document text); four PDFs come with the data package, the other three are downloaded from their publishers.

**Corpus (10 documents, 250 passages, 1,220 windows):** Shadeed (2019) FHI paper; Shadeed (2023) SCS-CN extreme floods; FEMA P-424 (2010) Chapter 5 "Making Schools Safe From Flooding" (PDF pages 151–239); GADRRRES Comprehensive School Safety Framework 2022–2030; UNISDR (2009) Terminology on Disaster Risk Reduction in English and in its official Arabic edition; USDA NRCS NEH 630 Chapter 10 (the source of the SCS-CN equation); the project's `METHODOLOGY.md`, `SCIENTIFIC_DECISIONS.md`, `DATA_SOURCES.md`. Not included: Shadeed & Almasri (2010) (no open PDF found).

| File in `rag/index/` | Content |
| --- | --- |
| `chunks.jsonl` | One passage per line: `chunk_id`, `doc_id`, `title`, `citation`, `url`, `page` (PDF page; empty for project documents), `page_label` (printed page, e.g. `5-34` in FEMA P-424), `section` (heading path for project documents), `text` (300–500 words, never across a page or section) |
| `embeddings.npy` | Vectors of overlapping 90-word windows of each passage (model `paraphrase-multilingual-MiniLM-L12-v2` reads at most 128 tokens), L2-normalised |
| `window_owner.npy` | Passage number of each window |
| `index_meta.json` | Model, build time, git commit, counts, thresholds, and `corpus`: file, size and SHA-256 of every corpus document and of the manifest (text files hashed with LF line endings, so a Windows checkout gives the same value) |

**Search:** `src.rag.search_documents(query, k=5)` → `status` `ok` with passages (`passage`, `doc_id`, `page`, `page_label`, `section`, `cite`, `score`), or `no_matching_passage` (best score < 0.62 or best cosine < 0.25), or `index_missing`. Every result has `index` (`src.rag.index_status`): `index_built_utc`, `corpus_recorded`, `corpus_changed` and the documents changed, added or missing since the build; the MCP tool copies it to `technical.index` and adds the warning `documents_index_outdated` when the corpus changed. Score = cosine of the best window + 0.35 × normalised BM25 of the English terms; Arabic questions are expanded with a fixed glossary of project terms (`src.rag.GLOSSARY`). A functional retrieval test (`tests/test_rag.py`) checks that 10 fixed questions (6 in Arabic) find the expected document and page in the top 3 (at least 8 of 10) and that 4 off-topic questions return "no matching passage". The questions were written while building the index, so the test checks the mechanics, not unseen questions.

**Reference lists are left out** (`skip` in `rag/corpus/manifest.json`: Shadeed 2019 and 2023 from "References", FEMA P-424 §5.7; the FEMA §5.8 glossary stays): they match many search words but answer nothing. **Known limitation:** a very short definition question can score just under the threshold, because a short question embeds far from long technical passages; lowering the threshold would let off-topic questions through. The same content is found when the question names the method, and definitions of the project's terms come with every MCP answer (`fields`).

**Rebuild** after any change to a corpus document (`docs/METHODOLOGY.md`, `docs/SCIENTIFIC_DECISIONS.md`, `docs/DATA_SOURCES.md`, a PDF or the manifest); `search_documents` says when this is needed.

**Layer catalogue:** `catalogue/layers.yaml`, read by `src/catalogue.py` (`list_layers`, `describe_layer`); 14 layers with name (ar/en), source, licence, coverage, CRS, resolution, fields/units, date, query capability (`point`, `distance`, `area`, `aggregate`, `lookup`, `search`) and limits. `tests/test_catalogue.py` checks that it loads and is complete.

## How the layers were prepared

### Conventions

| Convention | Value |
| --- | --- |
| Working CRS | EPSG:28191 (Palestine 1923 / Palestine Grid), the same as the two rasters |
| Master grid | The grid of `wb_S.tif`: 653 columns × 1338 rows, 100 m cells, top-left E 138,561 / N 217,338. Every new raster must match it cell for cell |
| School ID | `school_id`, text, plus `source` (`OSM`, `MOE2015`) and `source_id` (original ID). OSM schools are `NBL-0001…`, MoE schools `NBL-1001…`, so they never collide. IDs are never regenerated |
| Formats | Vector GeoPackage (.gpkg); raster GeoTIFF; tables CSV UTF-8 (`utf-8-sig` so Arabic opens in Excel); maps PNG 200 dpi |
| File names | lower_case_with_underscores; step suffixes (`_raw`, `_clean`) |

### Raster coordinate system

- `wb_fhi.tif` and `wb_S.tif` carry only `LOCAL_CS["Palestine 1923 / Palestine Grid"]` (metres), with **no EPSG code** in the file or its side files (`.aux.xml`, `.xml`).
- Checked in QGIS: with the layer CRS set to **EPSG:28191**, the S = 90 cells (lowest retention, mostly built-up) sit on the built-up areas of Nablus city, Balata and Askar camps, Asira ash-Shamaliya, Beit Iba, Beit Furik and nearby villages on the OpenStreetMap basemap. No systematic shift was visible. Some newer built-up areas are not covered, which is expected for older land-use data.
- **Rule:** both rasters are read as EPSG:28191, assigned explicitly (`crs="EPSG:28191"` in Python, Set Layer CRS in QGIS); the file's CRS is not relied on.
- FHI classes are computed only by `src/fhi.py` (T2); no notebook re-implements them.

### Primary school layer: Ministry of Education / UNICEF 2015

Notebook: `notebooks/13_moe2015_schools.ipynb`.

1. Clipped to the COD-AB Nablus polygon: **323 schools** (230 in the Nablus education directorate, 90 in South Nablus, 3 listed under Salfit). No duplicate school codes.
2. **IDs:** `NBL-1001` onwards (`source = MOE2015`, `source_id = schid`).
3. **Sampling:** one 100 m FHI and S cell per school (point sample, no buffer). Classes by T2: Very high 189 (58.5%), High 100 (31.0%), Medium 33 (10.2%), Low 1 (0.3%). The classes match `data/processed/fhi/wb_fhi_class.tif` at all 323 school cells.
4. **Counts at their own year:** MoE 2015 list = 323; PCBS 2014/2015 = 303; PCBS 2024/2025 = 347; OSM 2026 = 217 without settlement schools. 215 of the 323 MoE schools have an OSM school within 150 m. Why the 2015 list has more schools in Nablus than PCBS counted for 2014/2015 is not explained by the sources.
5. **Primary layer (T6).** The MoE list is the primary school layer; OSM is for comparison only and records are never merged. Added fields: `authority_inferred` (A5: code prefix 40 = UNRWA, "خاصة"/"خاصه" in the name = private, otherwise government: 303 / 15 / 5), `locality_name` and `locality_code` (91 and 93 of 323 in the source, never guessed), `x`, `y`, `row`, `col` (master-grid cell). All 323 schools are on valid S and FHI cells. 2 schools share exact coordinates and 41 share a 100 m cell with another school; all are kept (A7). Checks: `results/schools_primary_moe2015_checks.csv`.
6. **Limitations.** The list is from 2015. It has 5 private schools where PCBS counts 50 for 2024/2025. The authority is inferred, not an official field. A school is the MoE point, not a building footprint (A7).

### NBL-1071: locality rule

The school "خربة الطويل الأساسية المختلطة" is filed by the Ministry under Aqraba (`moe_locid` 151270), but its point lies inside the PCBS locality **الطويل وتل الخشبة / Alttawel and Tall al Khashaba** (`11151311`, 107 people in the 2017 census), 50 m from the Aqraba boundary. The Ministry list has no code of its own for al-Tawil.

- **Rule:** for every PCBS statistic and every grouping by locality, the school belongs to **al-Tawil** (PCBS boundary, the same point-in-polygon rule as the other 322 schools). "Aqraba" stays as the Ministry's administrative label and is shown next to it in the school card.
- **Reasons:** the school's own name says Khirbet al-Tawil; one rule applies to all schools; no value is moved between PCBS geographies.
- The `method` value "polygon and MoE code DISAGREE: review" in `school_locality_nablus.csv` stays as the marker that the two sources differ. `aggregate` by `locality` uses the polygon. Test: `tests/test_pcbs.py::test_nbl_1071_locality_decision`.

### OSM comparison layer

Source: HOT OSM export, snapshot 2026-12-02. Notebook: `notebooks/11_schools.ipynb`. Counts at each step: `results/school_cleaning_log.csv`.

1. **Scope.** Nablus Governorate (COD-AB `PSE.001.004`). Kindergartens, colleges and universities are excluded, matching the PCBS definition of a school.
2. **`building=school` features.** This export stores `amenity` and `building` as separate features. In Nablus, 48 of the 56 features tagged only `building=school` lie inside or within 100 m of a known school (they are its buildings) and were dropped. The other 8 were kept as possible extra schools (`tag_src = building`).
3. **Polygons → points** with `representative_point()` (always inside the building, unlike a centroid).
4. **Duplicates.** A point and a polygon within 50 m with one name (or none) = the same school: one record is kept at the polygon location with the point's name. Two or more *different* names around one building = separate schools on one campus: the named points are kept and the unnamed compound polygon is dropped. Review file: `results/duplicates_review_nablus.csv`.
5. **Hebrew-named schools** (Israeli settlement schools, 14 in Nablus) are flagged in `hebrew_name`, not deleted. PCBS does not count them, so the PCBS comparison uses the count without them. Unnamed settlement schools cannot be identified this way.
6. **Result:** 231 schools (217 without the Hebrew-named ones) vs 347 counted by PCBS for 2024/2025: OSM covers about 63% of officially counted schools.
7. **Sampling.** One 100 m FHI and S cell per school; classes by T2: Very high 154, High 47, Medium 26, Low 4.

### Locality locations in the gazetteer

`scripts/build_gazetteer.py`. A MoE locality that the GeoNames rule cannot place gets a point only if three conditions hold:

1. its code has a valid, non-empty PCBS polygon (joined by code, never by name);
2. at least one of that locality's own MoE schools lies inside the polygon;
3. the point is `polygon.representative_point()`: a point guaranteed to be inside the boundary. **It is not a settlement centre and not a verified coordinate.**

Every locality row says how it was placed: `location_method` (`geonames_point` / `pcbs_polygon_representative_point` / empty), `location_check` (e.g. "11 of 11 schools of this locality inside PCBS polygon 11151215") and `name_en_source`. No GeoNames and PCBS records are merged by similar name. The Arabic name stays the MoE name (9 localities have none in the MoE list); the English name is the PCBS name. Without the PCBS files the builder falls back to the GeoNames-only result.

| | GeoNames rule | With PCBS polygons |
| --- | --- | --- |
| West Bank (422 MoE localities) | 324 located | **416 located**: 324 GeoNames + 92 PCBS; **6 not located** |
| Nablus Governorate (26) | 23 | **26**: 23 GeoNames + 3 PCBS (حوارة / Huwwara, بيتا / Beita, زيتا جماعين / Zeita Jamma'in) |

The 6 localities still without a location (mostly camps whose schools lie just outside the PCBS camp polygon): 100635 مخيم طولكرم, 10195 عابا (الغربية), 201075 عزبة الطبيب, 301645 مخيم سلواد, 301830 مخيم الأمعري, 502680 بيت عنون. 19 located localities have some of their schools outside their polygon (e.g. الشواورة, one school 12 km away); the location is still inside the polygon and the count is in `location_check`.

Effects on the tools: English "Beita" is ambiguous (`loc:151215` Beita (PCBS) vs `gn:284361` Baytā at Taḩtā); Arabic بيتا resolves to `loc:151215`. `search_places` shows `location_method`; for a PCBS point it says in both languages that the point is inside the boundary and is not the town centre. Tests: `tests/test_gazetteer_localities.py`.
