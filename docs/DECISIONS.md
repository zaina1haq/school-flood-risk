# Decisions

Each section has one owner, who is the only person who edits it.

**Decision records:**
- Professors (meeting of Sunday 6 Dec 2026): `docs/MEETING_2026-12-11_DECISIONS.md`.
- Team decisions (11 Dec 2026): `docs/TEAM_DECISIONS_2026-12-11.md`.
- Plan: `docs/PLAN.md`.

The conventions below remain valid.

**Git workflow (agreed 11 Dec 2026):**
- Zaina works on `zaina` and Basmala on `basmala`.
- `main` is the shared integration branch.
- Completed and validated work goes into `main` through a Pull Request, after the other person has reviewed it.
- Nobody commits, pushes, merges or switches branches on someone else's behalf.

## 1. Conventions (agreed for the weekend, from the Shared Plan, 4 Dec 2026) [both]

| # | Convention | Value |
| --- | --- | --- |
| 1 | Working CRS | EPSG:28191 (Palestine 1923 / Palestine Grid), same as the two rasters |
| 2 | Master grid | The grid of `wb_S.tif`: 653 columns × 1338 rows, 100 m cells, top-left E 138,561 / N 217,338. Every new raster must match it cell for cell |
| 3 | School ID | `school_id`, text, `NBL-0001`, `NBL-0002`, … plus `source` (`OSM`, `MOE2015`, `GEOMOLG`) and `source_id` (original ID). Never regenerate IDs once shared |
| 4 | Formats | Vector GeoPackage (.gpkg); raster GeoTIFF; tables CSV UTF-8 (`utf-8-sig` so Arabic opens in Excel); maps PNG 200 dpi |
| 5 | File names | lower_case_with_underscores; step suffixes (`_raw`, `_clean`); notebooks numbered by owner: `0x_*.ipynb` = Zaina, `1x_*.ipynb` = Basmala |

## Ownership

- **Zaina:** rasters (FHI, S, CN), rainfall, runoff, MCP server, assistant (LLM ↔ MCP).
- **Basmala:** school layers, PCBS import and crosswalk, RAG index, layer catalogue, Streamlit chat-and-map interface.
- Each person edits only her own notebooks.

## 2. Rasters and runoff [Zaina]

### 2026-12-04 — Raster CRS check (Zaina)

- `wb_fhi.tif` and `wb_S.tif` carry only `LOCAL_CS["Palestine 1923 / Palestine Grid"]` (metres),
  with **no EPSG code** in the file or its side files (`.aux.xml`, `.xml`).
- Checked in QGIS: after setting the layer CRS to **EPSG:28191**, the S = 90 cells (lowest
  retention, mostly built-up) sit on the built-up areas of Nablus city, Balata and Askar camps,
  Asira ash-Shamaliya, Beit Iba, Beit Furik and nearby villages on the OpenStreetMap basemap.
  No systematic shift was visible. Some newer built-up areas are not covered, which is expected
  for older land-use data.
- **Decision:** treat both rasters as EPSG:28191 and **assign it explicitly** when reading them
  (e.g. `crs="EPSG:28191"` in Python, Set Layer CRS in QGIS). Do not rely on the file's CRS.

### 2026-12-11 — FHI classification rule (Zaina, team decision T2)

- **Breaks:** 3.77 / 4.63 / 5.13 / 5.65, recomputed by Jenks on all valid cells. This is Dr. Shadeed's method; the numbers were not published.
- **Rule:** round FHI to 2 decimals; a value equal to a break goes to the **lower** class; NoData → class 0.
- **Code:** `src/fhi.py` (Step 1.2). Every notebook uses this function and never re-implements it.

## 3. Nablus school layer (B3) [Basmala, 5 Dec 2026]

Source: HOT OSM export, snapshot 2026-12-02. Notebook: `notebooks/11_schools.ipynb`. Counts at each step: `results/school_cleaning_log.csv`.

1. **Scope.** Pilot area = Nablus Governorate, COD-AB ADM2 `PSE.001.004` (605 km²; the code was `PS0115` in the 5 Dec file and is kept in `adm2_srcid`). Kindergartens, colleges and universities are excluded, matching the PCBS definition of a school.
2. **`building=school` features.** This export stores `amenity` and `building` as separate features. In Nablus, 48 of the 56 features tagged only `building=school` lie inside or within 100 m of a known school (they are its buildings) and were dropped. The other 8 were kept as possible extra schools (`tag_src = building`).
3. **Polygons → points** with `representative_point()` (always inside the building, unlike a centroid).
4. **Duplicates.** Most polygons have no name; the points carry the names. A point and a polygon within 50 m with one name (or none) = the same school: one record is kept at the polygon location with the point's name copied onto it. Two or more *different* names around one building = separate schools on one campus: the named points are kept and the unnamed compound polygon is dropped. Review file: `results/duplicates_review_nablus.csv`.
5. **Hebrew-named schools** (Israeli settlement schools, 14 in Nablus) are flagged in `hebrew_name`, not deleted. PCBS does not count them, so the PCBS comparison uses the count without them. Unnamed settlement schools cannot be identified this way.
6. **Result:** 231 schools (217 without the Hebrew-named ones) vs 347 counted by PCBS for 2024/2025 → OSM covers about 63% of officially counted schools.
7. **Hazard sampling (B5, Step 1.5).** One 100 m FHI and S cell per school (point sample, no buffer). FHI classes by team decision T2 (`src.fhi.classify_fhi`): Very high 154, High 47, Medium 26, Low 4. CN = 25400 / (S + 254).
8. **Class change of 11 Dec.** On 5 Dec a value equal to a break went to the upper class; under T2 it goes to the lower class. 10 of the 231 schools moved down one class (6 Very high → High, 4 High → Medium), all with FHI exactly 5.65 or 5.13. List: `results/fhi_class_changes_schools.csv`.

## 4. Primary school layer: Ministry of Education / UNICEF 2015 [Basmala, 5 Dec 2026, updated 11 Dec]

Notebook: `notebooks/13_moe2015_schools.ipynb`.

1. Clipped to the same COD-AB Nablus polygon: **323 schools** (230 in the Nablus education directorate, 90 in South Nablus, 3 listed under Salfit). No duplicate school codes.
2. **IDs:** `NBL-1001` onwards (`source = MOE2015`, `source_id = schid`), so they never collide with the OSM IDs `NBL-0001…`. Checked on 11 Dec: unchanged for all 323 schools.
3. Same FHI/S point sampling as the OSM layer. Classes by T2: Very high 189 (58.5%), High 100 (31.0%), Medium 33 (10.2%), Low 1 (0.3%). Compared with 5 Dec, 10 schools moved down one class (6 Very high → High, 4 High → Medium), all with FHI exactly on a break. The classes match `data/processed/fhi/wb_fhi_class.tif` at all 323 school cells.
4. **Counts at their own year:** MoE 2015 list = 323; PCBS 2014/2015 = 303; PCBS 2024/2025 = 347; OSM 2026 = 217 without settlement schools. 215 of the 323 MoE schools have an OSM school within 150 m.
5. **Primary layer (T6, Step 1.4).** The MoE list is the primary school layer; OSM is for comparison only and records are never merged. File: `data/processed/schools_primary_moe2015.gpkg` (layer `schools`, EPSG:28191), built in notebook 13. Added fields: `authority_inferred` (A5: code prefix 40 = UNRWA, "خاصة"/"خاصه" in the name = private, otherwise government: 303 / 15 / 5), `locality_name` and `locality_code` (91 and 93 of 323 in the source, never guessed), `x`, `y`, `row`, `col` (master-grid cell). All 323 schools are on valid S and FHI cells. 2 schools share exact coordinates and 41 share a 100 m cell with another school; all are kept (A7). Checks: `results/schools_primary_moe2015_checks.csv`.
6. **Limitations.** The list is from 2015. It has 5 private schools where PCBS counts 50 for 2024/2025. The authority is inferred, not an official field. A school is the MoE point, not a building footprint (A7).
7. **NBL-1071 locality (decided 16 Dec 2026, Basmala; audit finding AUD2-F07).** The school "خربة الطويل الأساسية المختلطة" is filed by the Ministry under Aqraba (`moe_locid` 151270), but its point lies inside the PCBS locality **الطويل وتل الخشبة / Alttawel and Tall al Khashaba** (`11151311`, 107 people in the 2017 census), 50 m from the Aqraba boundary. The Ministry list has no code of its own for al-Tawil. **Decision:** for every PCBS statistic and every grouping by locality, the school belongs to **al-Tawil** (PCBS boundary, the same point-in-polygon rule as the other 322 schools; PCBS publishes al-Tawil as its own locality, so counting the school under Aqraba would move it between geographies). "Aqraba" stays as the Ministry's administrative label and is shown next to it in the school card. Reasons: the school's own name says Khirbet al-Tawil, one rule for all schools, and no value is moved between PCBS geographies. No data or code change: `aggregate` by `locality` already uses the polygon. The `method` value "polygon and MoE code DISAGREE: review" in `school_locality_nablus.csv` stays as the marker that the two sources differ; this item is the decision. Test: `tests/test_pcbs.py::test_nbl_1071_locality_decision`.

**Open questions of 5 Dec**, answered by the team decisions of 11 Dec: the authoritative layer is MoE 2015 (T6); enrolment is not needed (D4); FHI does not rank schools on its own, it is shown beside the forecast runoff (T10). Still unexplained: why the 2015 list has more schools in Nablus than PCBS counted for 2014/2015 (323 vs 303).
