# Decisions

Each section has one owner, who is the only person who edits it. Everything here is provisional until the meeting on Sunday 6 December 2026.

## 1. Conventions (agreed for the weekend, from the Shared Plan, 4 Dec 2026) [both]

| # | Convention | Value |
| --- | --- | --- |
| 1 | Working CRS | EPSG:28191 (Palestine 1923 / Palestine Grid), same as the two rasters |
| 2 | Master grid | The grid of `wb_S.tif`: 653 columns × 1338 rows, 100 m cells, top-left E 138,561 / N 217,338. Every new raster must match it cell for cell |
| 3 | School ID | `school_id`, text, `NBL-0001`, `NBL-0002`, … plus `source` (`OSM`, `MOE2015`, `GEOMOLG`) and `source_id` (original ID). Never regenerate IDs once shared |
| 4 | Formats | Vector GeoPackage (.gpkg); raster GeoTIFF; tables CSV UTF-8 (`utf-8-sig` so Arabic opens in Excel); maps PNG 200 dpi |
| 5 | File names | lower_case_with_underscores; step suffixes (`_raw`, `_clean`); notebooks numbered by owner: `0x_*.ipynb` = Zaina, `1x_*.ipynb` = Basmala |

## Ownership

- Zaina: rasters (FHI, S, CN, runoff, DEM). Basmala: vectors, PCBS, Open-Meteo, papers.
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

## 3. Nablus school layer (B3) [Basmala, 5 Dec 2026]

Source: HOT OSM export, snapshot 2026-12-02. Notebook: `notebooks/11_schools.ipynb`. Counts at each step: `results/school_cleaning_log.csv`.

1. **Scope.** Pilot area = Nablus Governorate, COD-AB ADM2 `PS0115` (605 km²). Kindergartens, colleges and universities are excluded, matching the PCBS definition of a school.
2. **`building=school` features.** This export stores `amenity` and `building` as separate features. In Nablus, 48 of the 56 features tagged only `building=school` lie inside or within 100 m of a known school (they are its buildings) and were dropped. The other 8 were kept as possible extra schools (`tag_src = building`).
3. **Polygons → points** with `representative_point()` (always inside the building, unlike a centroid).
4. **Duplicates.** Most polygons have no name; the points carry the names. A point and a polygon within 50 m with one name (or none) = the same school: one record is kept at the polygon location with the point's name copied onto it. Two or more *different* names around one building = separate schools on one campus: the named points are kept and the unnamed compound polygon is dropped. Review file: `results/duplicates_review_nablus.csv`.
5. **Hebrew-named schools** (Israeli settlement schools, 14 in Nablus) are flagged in `hebrew_name`, not deleted. PCBS does not count them, so the PCBS comparison uses the count without them. Unnamed settlement schools cannot be identified this way.
6. **Result:** 231 schools (217 without the Hebrew-named ones) vs 347 counted by PCBS for 2024/2025 → OSM covers about 63% of officially counted schools.
7. **Hazard sampling (B5).** One 100 m FHI and S cell per school (point sample, no buffer). FHI classes use Zaina's provisional breaks (`results/fhi_breaks_provisional.json`), not Dr. Shadeed's official ones. CN = 25400 / (S + 254).

## 4. Second school layer: Ministry of Education / UNICEF 2015 [Basmala, 5 Dec 2026]

Notebook: `notebooks/13_moe2015_schools.ipynb`.

1. Clipped to the same COD-AB Nablus polygon: **323 schools** (230 in the Nablus education directorate, 90 in South Nablus, 3 listed under Salfit). No duplicate school codes.
2. **IDs:** `NBL-1001` onwards (`source = MOE2015`, `source_id = schid`), so they never collide with the OSM IDs `NBL-0001…`.
3. Same FHI/S point sampling and provisional classes as the OSM layer. Very high 195 (60%), High 98 (30%), Medium 29 (9%), Low 1.
4. **Counts at their own year:** MoE 2015 list = 323; PCBS 2014/2015 = 303; PCBS 2024/2025 = 347; OSM 2026 = 217 without settlement schools. 215 of the 323 MoE schools have an OSM school within 150 m.
5. The MoE list has official codes and covers more schools, but it is ten years old; OSM is current but incomplete. Neither is treated as authoritative yet.

**Open questions for Sunday:** which school layer is authoritative, and whether a current MoE list with codes (and enrolment) can be shared; why the 2015 list has more schools in Nablus than PCBS counted for 2014/2015 (323 vs 303); whether FHI alone can rank schools, since 60–70% of Nablus schools fall in the top class (built-up land and population density are two of the FHI criteria).
