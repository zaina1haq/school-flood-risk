# data/

Data files are **not** in Git. They come with the data package `Sayl_data_package.zip`, which is distributed separately from the source code; unzip it at the project root (`docs/SETUP_GUIDE.md` §2). Newer forecasts are produced on the machine by the forecast refresh (`docs/FORECAST_REFRESH.md`).

| Folder | Contents |
| --- | --- |
| `raw/wb_FHI/` | `wb_fhi.tif`, `wb_S.tif` and auxiliary files (from `wb_FH.rar`, Dr. Sameer Shadeed; shared only with his permission) |
| `raw/schools/` | `hotosm_pse_education_facilities_osm.gpkg` (+ metadata JSON) |
| `raw/schools_moe2015/` | `schools_WB.shp` (MoE/UNICEF 2015) |
| `raw/boundaries/` | COD-AB shapefiles `pse_admin0/1/2`, lines, points |
| `raw/pcbs/` | `pcbs_schools_2011-2024.xlsx`; `hub/` PCBS Spatial Data Download Hub layers + `manifest.json` |
| `processed/` | `schools_primary_moe2015.gpkg` (primary school layer: 323 points, layer `schools`), `nablus_governorate.gpkg`, `schools_nablus_clean.gpkg`, `schools_fhi_nablus.gpkg`, `school_screening_nablus_<run>.gpkg` (nb 15) (all EPSG:28191); `forecast_latest.json` (pointer to tomorrow's forecast) and the refresh status files |
| `processed/fhi/`, `processed/rain/`, `processed/runoff/` | FHI class raster, rainfall and runoff rasters on the master grid (+ `.json` sidecars and completion manifests) |
| `processed/pcbs/` | PCBS indicators, geography crosswalk and locality layers (`scripts/import_pcbs.py`) |
| `processed/gazetteer/` | `gazetteer.csv` + `gazetteer.json` (built by `scripts/build_gazetteer.py`; needed by the MCP server) |
| `processed/ui/` | FHI class overlay for the interfaces (`scripts/make_ui_overlays.py`) |
| `processed/notebook05/` | rasters written by notebook 05 when it is run (Q of the newest forecast and Ia); not used by the system and not in the data package |
| `external/` | `openmeteo/<run>/` archived ECMWF IFS downloads (raw JSON + `manifest.json`); `geonames/<date>/` GeoNames PS snapshot + `manifest.json` |

Every source dataset, with its URL, licence and download date, is described in `docs/DATA_SOURCES.md`; the columns of the layers and tables in `docs/DATA_DICTIONARY.md`.
