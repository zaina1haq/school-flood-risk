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
RAIN_WINDOW_HOURS = 24                        # configurable default

# --- School neighbourhoods I2 (T3, A3, A4) --------------------------------
I2_RADII_M = (250, 500)
COVERAGE_OK = 0.80          # >= 80 % valid cells -> "ok"
COVERAGE_MIN = 0.50         # 50-80 % -> "partial"; < 50 % -> "insufficient"

# --- Units -----------------------------------------------------------------
DUNUM_M2 = 1000.0           # 1 dunum = 1,000 m2
