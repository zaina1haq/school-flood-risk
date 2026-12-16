# data/

Data files are **not** in Git. They live on the shared Google Drive folder `school-flood-data/`; sync it into this folder.

| Folder | Contents | Owner |
| --- | --- | --- |
| `raw/wb_FHI/` | `wb_fhi.tif`, `wb_S.tif` and auxiliary files (from `wb_FH.rar`, Dr. Shadeed) | Zaina |
| `raw/schools/` | `hotosm_pse_education_facilities_osm.gpkg` (+ metadata JSON) | Basmala |
| `raw/schools_moe2015/` | `schools_WB.shp` (MoE/UNICEF 2015) | Basmala |
| `raw/boundaries/` | COD-AB shapefiles `pse_admin0/1/2`, lines, points | Basmala |
| `raw/pcbs/` | `pcbs_schools_2011-2024.xlsx` | Basmala |
| `processed/` | `schools_primary_moe2015.gpkg` (primary school layer, Step 1.4: 323 points, layer `schools`; replaces the earlier `schools_nablus_moe2015_clean.gpkg`, which no notebook writes any more), `nablus_governorate.gpkg`, `schools_nablus_clean.gpkg`, `schools_fhi_nablus.gpkg`, `school_screening_nablus_<run>.gpkg` (Step 5.1, nb 15) (all EPSG:28191) | Basmala |
| `processed/fhi/`, `processed/rain/`, `processed/runoff/` | FHI class raster, rainfall and runoff rasters on the master grid (+ `.json` sidecars) | Zaina |
| `external/` | API samples (Open-Meteo JSON, Basmala); `openmeteo/<run>/` archived ECMWF IFS runs (Zaina); `handoffs_received/` received handoff ZIPs + READMEs (Zaina); `geonames/<date>/` GeoNames PS snapshot + `manifest.json` (Zaina, MCP Part A) | Basmala / Zaina |
| `processed/gazetteer/` | `gazetteer.csv` + `gazetteer.json` (built by `scripts/build_gazetteer.py`; needed by the MCP server) | Zaina |

Every file is described in `docs/DATA_SOURCES.md`.
