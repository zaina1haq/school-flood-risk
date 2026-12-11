"""Build the TEST rainfall and runoff rasters (Step 2.3, handoff H3).

Uniform storms of 50, 80 and 100 mm on every cell, and the runoff they give with
each cell's own S. They let Step 5.1 (school indicators I1/I2) be built and tested
before the real ECMWF IFS forecast raster exists (Step 3.x).

data/processed/ is not in git, so each team member runs this once:

    .venv\\Scripts\\python.exe scripts/make_test_rasters.py

Outputs (data/processed/runoff/):
    TEST_wb_R_uniform50.tif / .json    TEST_wb_Q_uniform50.tif / .json
    TEST_wb_R_uniform80.tif / .json    TEST_wb_Q_uniform80.tif / .json
    TEST_wb_R_uniform100.tif / .json   TEST_wb_Q_uniform100.tif / .json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401  (must come before rasterio: fixes the PROJ env vars)
import numpy as np  # noqa: E402

from src import config  # noqa: E402
from src.grid import master_profile, read_raster  # noqa: E402
from src.runoff import runoff_raster, uniform_rain, write_raster  # noqa: E402

OUT = config.DATA_PROCESSED / "runoff"
STORMS_MM = (50, 80, 100)


def main() -> None:
    S, s_profile = read_raster(config.S_PATH)
    for mm in STORMS_MM:
        R = uniform_rain(mm)
        Q = runoff_raster(R, master_profile(), S, s_profile)
        common = {"scenario": f"TEST uniform {mm} mm, not a forecast",
                  "S_source": config.S_PATH.name, "ia_ratio": config.IA_RATIO}
        write_raster(OUT / f"TEST_wb_R_uniform{mm}.tif", R,
                     {**common, "variable": "R rainfall"})
        meta = write_raster(OUT / f"TEST_wb_Q_uniform{mm}.tif", Q,
                            {**common, "variable": "Q direct runoff (SCS-CN)",
                             "mean_Q_mm": round(float(np.nanmean(Q)), 2),
                             "valid_cells": int(np.isfinite(Q).sum())})
        print(f"{mm} mm: mean Q = {meta['mean_Q_mm']} mm on {meta['valid_cells']} cells")
    print("written to", OUT)


if __name__ == "__main__":
    main()
