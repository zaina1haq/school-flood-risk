"""FHI classes (Step 1.2, team decision T2).

Method: Dr. Shadeed's published method (Shadeed 2019, p. 12): 5 classes by Jenks
natural breaks. The numeric breaks are NOT published in the paper; Jenks recomputed
exactly on all 562,026 valid cells of wb_fhi.tif gives 3.77 / 4.63 / 5.13 / 5.65,
which reproduce the paper's class areas (Table 4).

Rule:
1. Round FHI to 2 decimals. The raster stores FHI as float32 with tiny noise
   (<= 9e-7): "5.65" exists as 5.6499996, 5.6500001 and 5.6500006. Comparing the
   raw floats would split cells with the same FHI between two classes.
2. A value equal to a break belongs to the LOWER class (ArcMap convention).
3. NoData (NaN) -> class 0 ("No data").

Every notebook and tool must use classify_fhi(); never re-implement the rule.
"""
import numpy as np

from src import config


def classify_fhi(fhi) -> np.ndarray:
    """FHI value(s) -> class 0..5 (0 = No data, 1 = Very low ... 5 = Very high)."""
    fhi = np.asarray(fhi, dtype="float64")
    rounded = np.round(fhi, config.FHI_DECIMALS)
    classes = np.digitize(rounded, config.FHI_BREAKS, right=True) + 1   # right=True: x == break -> lower class
    return np.where(np.isnan(fhi), 0, classes).astype("uint8")


def fhi_label(cls) -> np.ndarray:
    """Class number(s) -> English label(s)."""
    return np.vectorize(config.FHI_LABELS.get, otypes=[object])(np.asarray(cls))
