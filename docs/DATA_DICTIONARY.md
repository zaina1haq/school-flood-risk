# Data dictionary: school layers and screening table

**Owner:** Basmala. **Steps:** 1.4 (primary school layer), 5.1 (screening table). **CRS:** EPSG:28191 for every layer.

## Primary school layer

`data/processed/schools_primary_moe2015.gpkg`, layer `schools`, 323 points. Built in `notebooks/13_moe2015_schools.ipynb`.

| Column | Type | Meaning |
| --- | --- | --- |
| `school_id` | text | `NBL-1001` … `NBL-1323`. Never regenerated once shared. |
| `source` | text | `MOE2015` |
| `source_id` | text | MoE school code (`schid`, 8 digits) |
| `name`, `name_ar` | text | Name from the source's Arabic-name field, kept as given. For **229** schools (all in the Nablus education directorate, the same block that has no locality) the field is written in Latin letters and equals `name_en`; 1 more (NBL-1298, "روضة Step One") mixes Arabic and Latin. No official public list with the Arabic names was found (14 Dec); `results/school_names_review.csv` (`scripts/school_names_review.py`) lists 43 unofficial OSM Arabic names whose English names agree, to be confirmed against the directorate's list. The source field is never overwritten |
| `name_en` | text | English name as in the source; missing for 4 schools |
| `authority_inferred` | text | `government` / `UNRWA` / `private`, **inferred** (A5): code starting with 40 = UNRWA; "خاصة" or "خاصه" in the name = private; otherwise government |
| `locality_name`, `locality_code` | text | `locname` and `locid` from the source, present for 91 and 93 schools; empty = not in the source |
| `directorate` | text | Education directorate (Nablus, South Nablus, Salfit). Not the governorate. |
| `x`, `y` | float | Coordinates, metres |
| `row`, `col` | int | Master-grid cell that contains the school (`src.grid.cell_of`) = the I1 cell |

## School screening table

`results/school_screening_nablus_<run>.csv` and `data/processed/school_screening_nablus_<run>.gpkg` (layer `screening`), one row per school. Built in `notebooks/15_school_screening.ipynb` with `src/schools.py`.

Runs: `TEST_uniform50`, `TEST_uniform80`, `TEST_uniform100` (uniform rain on every cell: **scenarios, not forecasts**) and `ecmwf_ifs_<model run>_for<local date>` (forecast for one local day, T11).

**Final schema (H6, agreed 12 Dec, implemented 14 Dec).** 31 columns, in the order below; the list is `src.schools.SCREENING_COLUMNS` and a test fails if the table differs. Changes from the 11 Dec version: `status_250` / `status_500` renamed to `coverage_250` / `coverage_500`; `window_local_date` added after `run`; `runoff_status` added as the last column. No I3 columns (T15). Every value present in the 11 Dec tables is unchanged.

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
| `coverage_<r>` | text | A4 coverage: `ok` (≥ 80 % valid), `partial` (50–80 %), `insufficient` (< 50 %; the three statistics are then empty). Called `status_<r>` before 14 Dec |

### Forecast runoff status (T13)

| Column | Type | Meaning |
| --- | --- | --- |
| `runoff_status` | text | From `src.screening.runoff_status(Q_mm, pct_runoff_500, coverage_500)`, first match wins: school cell NoData → `insufficient_data`; Q > 0 at the school cell → `runoff_at_school`; 500 m coverage `insufficient` → `insufficient_data`; any valid cell within 500 m with Q > 0 → `runoff_nearby`; otherwise `no_modelled_runoff`. It **describes the model result**: it is not a warning, hazard level or risk class (T10). `no_modelled_runoff` is never "safe": answers add the not-a-guarantee sentence and the limitations |

Check (14 Dec): the counts reproduce Zaina's 12 Dec cross-check: 50 mm → 277 `runoff_at_school`, 44 `runoff_nearby`, 2 `no_modelled_runoff`; 80 and 100 mm → 323 `runoff_at_school`; 12 Dec forecast → 323 `no_modelled_runoff`.

### Not in the table (on purpose)

- No combined score, threshold, risk class or warning (T10). `runoff_status` is a description of the model result (T13), not a class of danger.
- No sort order column: sorting (T14) is done by the tools, by one named indicator.
- No I3 / upslope columns (T15: not implemented, future work).

## Other outputs of notebook 15

| File | Content |
| --- | --- |
| `results/school_screening_summary.csv` | One row per run: forecast local day, R range at the schools, schools with Q > 0, schools with runoff within 500 m, I2 coverage, `runoff_status` counts, closest school to runoff onset |
| `results/school_i1_vs_i2_TEST_uniform50.csv` | I1 against I2 on the 50 mm scenario (reproduces the decision review) |
| `results/school_screening_handcheck_TEST_uniform80.csv` | Five schools with their expected values, for the hand check in QGIS |

## PCBS indicators and geography crosswalk (Step 6.1, H7)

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

Two codes need a word (checked 17 Dec, when the table was copied into PostGIS):

- **`12410000` "Jerusalem J1" (القدس J1):** PCBS divides Jerusalem Governorate into J1, the part annexed by Israel in 1967, and J2, the rest, and its estimates layer publishes J1 as one row (10 values, 2017–2026). It is a statistical area, not a locality with a boundary: the PCBS localities layer has no polygon for it, so it has no crosswalk row. Kept as published; no school or map point can reach it. The database import lists it in `NO_POLYGON`.
- **`13503115` Khallet al Maiyya (Hebron):** the 2017 census layer gives males 1,076.649 and females 1,072.351 (both sexes 2,149). PCBS published the split with decimals; the values are kept exactly as published.

In PostGIS (`sfr.indicator`, `sfr.indicator_value`, filled with `load_postgis.py --pcbs`), all 8,221 values are identical to this file (exact comparison, 17 Dec), and the 56 empty values are NULL.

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
| `school_locality_nablus.csv` | The 323 schools → PCBS locality by point in polygon (`pcbs_loc_code`, names), with `moe_locid` / `moe_locname` and `method`: 92 "polygon and MoE code agree", 230 "polygon (no MoE code)", 1 "DISAGREE: review" (NBL-1071: MoE says Aqraba, the point lies in Alttawel and Tall al Khashaba next to it; both kept. **Decided 16 Dec:** al-Tawil for statistics and grouping by locality, Aqraba as the Ministry label only; `docs/DECISIONS.md` §4 item 7) |
| `moe_localities_westbank.csv` | Every MoE 2015 locality code in the West Bank → PCBS locality (`match`, `name_differs`, `n_schools`) |
| `results/pcbs_value_checks.csv` | Values checked against PCBS publications |

## Document index (RAG, Step 7.1, H8) and layer catalogue (Step 7.2)

**Build:** `python scripts/download_rag_corpus.py` (PDFs listed in `rag/corpus/manifest.json` → `rag/corpus/`), then `python scripts/build_rag_index.py` (first run downloads the embedding model, about 240 MB). The PDFs and the index are not in Git (they contain document text); share `rag/` on the Drive like `data/`.

**Corpus (10 documents, 253 passages and 1,223 windows since 17 Dec; 181 from 16 Dec, 188 before):** Shadeed (2019) FHI paper; Shadeed (2023) SCS-CN extreme floods; FEMA P-424 (2010) Chapter 5 "Making Schools Safe From Flooding" (PDF pages 151–239); GADRRRES Comprehensive School Safety Framework 2022–2030; UNISDR (2009) Terminology on Disaster Risk Reduction in English and in its official Arabic edition; USDA NRCS NEH 630 Chapter 10 (the source of the SCS-CN equation); our `METHODOLOGY.md`, `TEAM_DECISIONS_2026-12-11.md`, `DATA_SOURCES.md`. Not yet in: Shadeed & Almasri (2010) (no open PDF found).

| File in `rag/index/` | Content |
| --- | --- |
| `chunks.jsonl` | One passage per line: `chunk_id`, `doc_id`, `title`, `citation`, `url`, `page` (PDF page; empty for project documents), `page_label` (printed page, e.g. `5-34` in FEMA P-424), `section` (heading path for project documents), `text` (300–500 words, never across a page or section) |
| `embeddings.npy` | Vectors of overlapping 90-word windows of each passage (model `paraphrase-multilingual-MiniLM-L12-v2` reads at most 128 tokens), L2-normalised |
| `window_owner.npy` | Passage number of each window |
| `index_meta.json` | Model, build time, git commit, counts, thresholds, and since 16 Dec `corpus`: file, size and SHA-256 of every corpus document and of the manifest (text files hashed with LF line endings, so a Windows checkout gives the same value) |

**Search:** `src.rag.search_documents(query, k=5)` → `status` `ok` with passages (`passage`, `doc_id`, `page`, `page_label`, `section`, `cite`, `score`), or `no_matching_passage` (best score < 0.62 or best cosine < 0.25), or `index_missing`. Every result has `index` (`src.rag.index_status`): `index_built_utc`, `corpus_recorded`, `corpus_changed` and the documents changed, added or missing since the build; the MCP tool copies it to `technical.index` and adds the warning `documents_index_outdated` when the corpus changed (audit AUD2-F08). Score = cosine of the best window + 0.35 × normalised BM25 of the English terms; Arabic questions are expanded with a fixed glossary of project terms (`src.rag.GLOSSARY`). Retrieval test (`tests/test_rag.py`, `results/rag_retrieval_test.csv`): 10 / 10 questions (6 in Arabic) find the expected document and page in the top 3; 4 off-topic questions return "no matching passage". The questions were written while building the index, so this checks the mechanics, not unseen questions.

**16 Dec (audit AUD2-F08 / F09, Basmala):** index rebuilt on the current project documents (181 passages, 946 windows). Reference lists are left out (`skip` in `rag/corpus/manifest.json`: Shadeed 2019 and 2023 from "References", FEMA P-424 §5.7; the FEMA §5.8 glossary stays): they matched many search words but answer nothing, and one ranked first for a question about Ia. Thresholds unchanged (0.62 / 0.25 / 0.35): benchmark 10 / 10, off-topic 4 / 4. **Known limitation:** short definition questions such as "What is the curve number method?" (0.602) or "ما هو الاستخلاص الأولي؟" (0.597) score just under the threshold, because a short question embeds far from long technical passages; lowering the threshold would let off-topic questions through (they reach 0.49). The same content is found when the question names the method ("How is the SCS-CN runoff calculated?" → Shadeed 2023 p. 3, 1.10). Definitions of the project's terms come with every MCP answer (`fields`), so the agent should use those for "what is …" questions and the documents for how / why.

**17 Dec (Basmala, `docs/EMBEDDING_COMPARISON.md`):** the embedding model stays MiniLM after a comparison with multilingual-e5-base on 65 new held-out questions (not better in Arabic, no clear "nothing found" limit, 5 times larger). Three documents added for the missing concepts (runoff, Ia, S, CN from NEH 630; hazard, exposure, vulnerability, risk from UNISDR 2009 in English and Arabic), nine Arabic glossary terms, and a prose paragraph in METHODOLOGY §5 on why no modelled runoff is not safety. The two definition questions above are now answered (NEH 630 pp. 9 and 25). Benchmark 9 / 10 (the Arabic no-runoff-safe question dropped to rank 9; in English it is rank 1), off-topic 4 / 4; held-out Hit@3 0.68 → 0.70, Hit@5 0.74 → 0.81. Thresholds unchanged.

**Rebuild** after any change to a corpus document (`docs/METHODOLOGY.md`, `docs/TEAM_DECISIONS_2026-12-11.md`, `docs/DATA_SOURCES.md`, a PDF or the manifest); `search_documents` says when this is needed.

**Layer catalogue:** `catalogue/layers.yaml`, read by `src/catalogue.py` (`list_layers`, `describe_layer`); 14 layers with name (ar/en), source, licence, coverage, CRS, resolution, fields/units, date, query capability (`point`, `distance`, `area`, `aggregate`, `lookup`, `search`) and limits. `tests/test_catalogue.py` checks that it loads and is complete.
