"""Project-wide constants. Define each value ONCE here; never retype it in a notebook.

Decisions referenced: docs/TEAM_DECISIONS_2026-12-11.md (T1-T10, A1-A7).
"""
from pathlib import Path

# --- Folders --------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]          # repository root
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
DATA_EXTERNAL = ROOT / "data" / "external"
RESULTS = ROOT / "results"
MAPS = ROOT / "maps"

# --- Input rasters (Dr. Shadeed) -----------------------------------------
FHI_PATH = DATA_RAW / "wb_FHI" / "wb_fhi.tif"
S_PATH = DATA_RAW / "wb_FHI" / "wb_S.tif"

# --- Vector inputs (Basmala, H2) -------------------------------------------
# COD-AB v1 (valid from 2023-10-19), the HDX version received on 11 Dec (T9, amended 12 Dec).
BOUNDARIES_ADM2_PATH = DATA_RAW / "boundaries" / "pse_admin2.shp"
NABLUS_ADM2_PCODE = "PSE.001.004"   # old code PS0115 is in adm2_srcid
SCHOOLS_PRIMARY_PATH = DATA_PROCESSED / "schools_primary_moe2015.gpkg"   # layer "schools" (T6, Step 1.4)
SCHOOLS_PRIMARY_LAYER = "schools"

# --- PCBS statistics and geography crosswalk (Basmala, Step 6.1, H7) -------
PCBS_DIR = DATA_PROCESSED / "pcbs"
PCBS_INDICATORS_PATH = PCBS_DIR / "pcbs_indicators.csv"
PCBS_CROSSWALK_PATH = PCBS_DIR / "crosswalk_geography.csv"
PCBS_LOCALITIES_PATH = PCBS_DIR / "localities_pcbs.gpkg"            # layer "localities", EPSG:28191
PCBS_SCHOOL_LOCALITY_PATH = PCBS_DIR / "school_locality_nablus.csv"

# --- Coordinate reference system -----------------------------------------
# The rasters only carry a LOCAL_CS, so EPSG:28191 is always assigned explicitly.
CRS = "EPSG:28191"   # Palestine 1923 / Palestine Grid, metres

# --- Master grid = the grid of wb_S.tif (T8) ------------------------------
# Verified in notebooks/01 (results/raster_facts.csv).
GRID_WIDTH = 653          # columns
GRID_HEIGHT = 1338        # rows
CELL_SIZE = 100.0         # metres
GRID_LEFT = 138561.0      # x of the left edge
GRID_TOP = 217338.375     # y of the top edge

# --- FHI classes (T2, A2) --------------------------------------------------
FHI_DECIMALS = 2                              # round before classifying
FHI_BREAKS = (3.77, 4.63, 5.13, 5.65)         # inner breaks; value == break -> lower class
FHI_LABELS = {0: "No data", 1: "Very low", 2: "Low", 3: "Medium", 4: "High", 5: "Very high"}

# --- Runoff (T4) ----------------------------------------------------------
IA_RATIO = 0.2                                # Ia = 0.2 * S, never changed

# --- Rainfall (T7, T8, A1) ------------------------------------------------
RAIN_MODEL = "ecmwf_ifs"                      # never "best_match"
RAIN_TIMEZONE = "Asia/Hebron"                 # T11: window = TOMORROW's local calendar day, 00:00 -> 00:00
RAIN_MAX_LEAD_H = 90                          # IFS HRES is natively hourly to +90 h; later steps are interpolated
RAIN_META_URL = "https://api.open-meteo.com/data/ecmwf_ifs/static/meta.json"  # latest run time (used by the official Model Updates page)
RAIN_SINGLE_RUN_URL = "https://single-runs-api.open-meteo.com/v1/forecast"   # one pinned model run (`run=`); free, no key, non-commercial, CC BY 4.0
RAIN_AVAILABILITY_WAIT_MIN = 10  # Open-Meteo: wait 10 min after a run becomes available before using it
RAIN_CELL_SELECTION = "nearest"   # nearest model grid point (API default "land" picks by elevation)
RAIN_LATTICE_M = 3000.0           # request spacing (A6); model grid is ~9 km, so every point is hit
RAIN_LATTICE_MARGIN_M = 6000.0    # keep lattice points within this distance of a valid S cell
RAIN_BATCH_SIZE = 100             # locations per HTTP request
RAIN_MAX_LOCATIONS_PER_MIN = 500  # stay under the free limit of 600 calls/min, even if each location counts
RAIN_ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0), model ECMWF IFS HRES 9 km"
RAIN_ARCHIVE = DATA_EXTERNAL / "openmeteo"     # raw JSON + manifest per run
RAIN_OUT = DATA_PROCESSED / "rain"             # R rasters
RUNOFF_OUT = DATA_PROCESSED / "runoff"         # Q rasters (forecast runs and TEST scenarios)
# Pointer to the forecast run the tools should use (written atomically by Step 8.2 `refresh()`;
# until then the MCP server discovers runs from the metadata files in RAIN_OUT / RUNOFF_OUT).
FORECAST_POINTER = DATA_PROCESSED / "forecast_latest.json"
FORECAST_STATUS_NAME = "forecast_refresh_status.json"   # next to the pointer (AUD2-F03): last attempt / success

# --- Geographic search (MCP Part A, `search_places`) -------------------------
GEONAMES_SNAPSHOT_DIR = DATA_EXTERNAL / "geonames"        # dated GeoNames PS.zip files (CC BY 4.0)
GAZETTEER_PATH = DATA_PROCESSED / "gazetteer" / "gazetteer.csv"   # built by scripts/build_gazetteer.py

# --- School neighbourhoods I2 (T3, A3, A4) --------------------------------
I2_RADII_M = (250, 500)
COVERAGE_OK = 0.80          # >= 80 % valid cells -> "ok"
COVERAGE_MIN = 0.50         # 50-80 % -> "partial"; < 50 % -> "insufficient"

# --- Units -----------------------------------------------------------------
DUNUM_M2 = 1000.0           # 1 dunum = 1,000 m2
