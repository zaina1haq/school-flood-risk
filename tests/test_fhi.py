"""Step 1.2: tests for src/fhi.py (team decision T2)."""
import numpy as np
import pytest

from src import config
from src.fhi import classify_fhi, fhi_label
from src.grid import read_raster


@pytest.mark.parametrize("value, expected", [
    (1.83, 1), (3.77, 1),                 # a break value goes to the LOWER class
    (3.78, 2), (4.63, 2),
    (4.64, 3), (5.13, 3),
    (5.14, 4), (5.65, 4),
    (5.66, 5), (7.51, 5),
    (np.nan, 0),                          # NoData -> class 0
])
def test_class_edges(value, expected):
    assert int(classify_fhi(value)) == expected


def test_float32_noise_does_not_split_a_value():
    # the three float32 numbers stored for "5.65" in wb_fhi.tif must get ONE class
    noisy = np.array([5.649999618530273, 5.650000095367432, 5.65000057220459], dtype="float32")
    assert (classify_fhi(noisy) == 4).all()


def test_labels():
    assert list(fhi_label([0, 1, 5])) == ["No data", "Very low", "Very high"]


@pytest.mark.data
def test_west_bank_shares_match_decision_review():
    F, _ = read_raster(config.FHI_PATH)
    cls = classify_fhi(F)
    counts = np.bincount(cls[cls > 0], minlength=6)[1:]
    shares = 100 * counts / counts.sum()
    # expected from the decision review (docs/DECISION_REVIEW_2026-12-11.md, section 1)
    assert np.allclose(shares, [7.73, 15.09, 28.17, 36.59, 12.43], atol=0.01)
    # published areas, Shadeed (2019) Table 4: 432 / 836 / 1608 / 2046 / 702 km2
    area_km2 = counts * 0.01
    assert np.all(np.abs(area_km2 - [432, 836, 1608, 2046, 702]) <= 25)
