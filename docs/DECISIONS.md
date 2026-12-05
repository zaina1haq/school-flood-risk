# Decisions

## 2026-12-04 — Kickoff conventions (Zaina + Basmala)

1. **Working CRS:** EPSG:28191 (Palestine 1923 / Palestine Grid), same as Dr. Shadeed's rasters.
2. **Master grid:** grid of `wb_S.tif`: 653 cols × 1338 rows, 100 m cells,
   top-left corner E 138,561 / N 217,338. Every new raster must match it cell for cell.
3. **School ID:** `school_id` text, `NBL-0001`, `NBL-0002`, … plus `source` (OSM / MOE2015 / GEOMOLG)
   and `source_id` (original ID). IDs are never regenerated once created.
4. **Formats:** vector GeoPackage (.gpkg); raster GeoTIFF; tables CSV UTF-8; maps PNG 200 dpi.
5. **File names:** lower_case_with_underscores; step suffixes (`_raw`, `_clean`);
   notebooks numbered by owner: `0x_*.ipynb` = Zaina, `1x_*.ipynb` = Basmala.

## 2026-12-04 — Raster CRS check (Zaina)

- `wb_fhi.tif` and `wb_S.tif` carry only `LOCAL_CS["Palestine 1923 / Palestine Grid"]` (metres),
  with **no EPSG code** in the file or its side files (`.aux.xml`, `.xml`).
- Checked in QGIS: after setting the layer CRS to **EPSG:28191**, the S = 90 cells (lowest
  retention, mostly built-up) sit on the built-up areas of Nablus city, Balata and Askar camps,
  Asira ash-Shamaliya, Beit Iba, Beit Furik and nearby villages on the OpenStreetMap basemap.
  No systematic shift was visible. Some newer built-up areas are not covered, which is expected
  for older land-use data.
- **Decision:** treat both rasters as EPSG:28191 and **assign it explicitly** when reading them
  (e.g. `crs="EPSG:28191"` in Python, Set Layer CRS in QGIS). Do not rely on the file's CRS.

## Ownership
- Zaina: rasters (FHI, S, CN, runoff, DEM). Basmala: vectors, PCBS, Open-Meteo, papers.
- Each person edits only her own notebooks.