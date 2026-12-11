r"""Write the classified FHI raster for QGIS (Step 1.2 output, used in the QGIS validation).

    .venv\Scripts\python.exe scripts/make_fhi_class_raster.py

Output (data/processed/fhi/):
    wb_fhi_class.tif  classes 1-5 (T2: round to 2 dp, value = break -> lower class); NoData = NaN
    wb_fhi_class.json run metadata + cell count per class
    wb_fhi_class.qml  QGIS style (loaded automatically: same name as the .tif)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401  (must come before rasterio: fixes the PROJ env vars)
import numpy as np  # noqa: E402

from src import config  # noqa: E402
from src.fhi import classify_fhi  # noqa: E402
from src.grid import read_raster  # noqa: E402
from src.runoff import write_raster  # noqa: E402

OUT = config.DATA_PROCESSED / "fhi" / "wb_fhi_class.tif"
COLOURS = {1: "#1a9641", 2: "#a6d96a", 3: "#ffffbf", 4: "#fdae61", 5: "#d7191c"}


def main() -> None:
    fhi, _ = read_raster(config.FHI_PATH)
    cls = classify_fhi(fhi).astype("float32")
    cls[cls == 0] = np.nan                       # class 0 = NoData -> NaN in the file
    counts = {config.FHI_LABELS[k]: int((cls == k).sum()) for k in range(1, 6)}
    write_raster(OUT, cls, {"variable": "FHI class (1 Very low ... 5 Very high)", "units": "class",
                            "breaks": list(config.FHI_BREAKS), "rule": "round 2 dp; value = break -> lower class",
                            "source": config.FHI_PATH.name, "cells_per_class": counts})
    entries = "\n".join(
        f'      <paletteEntry value="{k}" color="{c}" alpha="255" label="{k} {config.FHI_LABELS[k]}"/>'
        for k, c in COLOURS.items())
    OUT.with_suffix(".qml").write_text(f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.28.0" styleCategories="Symbology">
  <pipe>
    <rasterrenderer type="paletted" band="1" opacity="1" alphaBand="-1" nodataColor="">
      <colorPalette>
{entries}
      </colorPalette>
    </rasterrenderer>
  </pipe>
</qgis>
""", encoding="utf-8")
    print("cells per class:", counts)
    print("written", OUT)


if __name__ == "__main__":
    main()
