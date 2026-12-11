# data/

Data files are **not** in Git. They live on the shared Google Drive folder `school-flood-data/`; sync it into this folder.

| Folder | Contents | Owner |
| --- | --- | --- |
| `raw/wb_FHI/` | `wb_fhi.tif`, `wb_S.tif` and auxiliary files (from `wb_FH.rar`, Dr. Shadeed) | Zaina |
| `raw/schools/` | `hotosm_pse_education_facilities_osm.gpkg` (+ metadata JSON) | Basmala |
| `raw/schools_moe2015/` | `schools_WB.shp` (MoE/UNICEF 2015) | Basmala |
| `raw/boundaries/` | COD-AB shapefiles `pse_admin0/1/2`, lines, points | Basmala |
| `raw/pcbs/` | `pcbs_schools_2011-2024.xlsx` | Basmala |
| `processed/` | `nablus_governorate.gpkg`, `schools_nablus_clean.gpkg`, `schools_fhi_nablus.gpkg`, `schools_primary_moe2015.gpkg` (primary school layer, Step 1.4) (all EPSG:28191) | Basmala |
| `external/` | API samples (Open-Meteo JSON) | Basmala |

Every file is described in `docs/DATA_SOURCES.md`.
