"""Step 1.1: tests for src/grid.py."""
import numpy as np
import pytest
from rasterio.transform import Affine

from src import config
from src.grid import assert_on_master_grid, cell_center, cell_of, master_profile, read_raster


# ---- tests that do not need the data ----------------------------------------

def test_cell_of_corners_and_outside():
    # centre of the top-left cell
    r, c = cell_of(config.GRID_LEFT + 50, config.GRID_TOP - 50)
    assert (int(r), int(c)) == (0, 0)
    # centre of the bottom-right cell
    r, c = cell_of(config.GRID_LEFT + 65250, config.GRID_TOP - 133750)
    assert (int(r), int(c)) == (config.GRID_HEIGHT - 1, config.GRID_WIDTH - 1)
    # a point left of the grid
    r, c = cell_of(config.GRID_LEFT - 1, config.GRID_TOP - 50)
    assert (int(r), int(c)) == (-1, -1)


def test_cell_center_round_trip():
    rows = np.array([0, 10, 1337]); cols = np.array([0, 20, 652])
    x, y = cell_center(rows, cols)
    r2, c2 = cell_of(x, y)
    assert (r2 == rows).all() and (c2 == cols).all()


def test_assert_on_master_grid_rejects_shifted_grid():
    good = master_profile()
    assert_on_master_grid(good)                       # no error
    bad = dict(good)
    bad["transform"] = Affine(100, 0, config.GRID_LEFT + 50, 0, -100, config.GRID_TOP)  # half a cell off
    with pytest.raises(ValueError):
        assert_on_master_grid(bad)
    bad = dict(good); bad["width"] = 652
    with pytest.raises(ValueError):
        assert_on_master_grid(bad)


# ---- tests on the real rasters (facts from results/raster_facts.csv) --------

@pytest.mark.data
def test_read_S():
    S, prof = read_raster(config.S_PATH)
    assert S.dtype == np.float64                     # uint16 converted to float
    valid = S[~np.isnan(S)]
    assert valid.size == 563_470
    assert valid.min() == 90 and valid.max() == 946
    assert not (S == 65535).any()                    # NoData became NaN
    assert_on_master_grid(prof)


@pytest.mark.data
def test_read_FHI():
    F, prof = read_raster(config.FHI_PATH)
    valid = F[~np.isnan(F)]
    assert valid.size == 562_026
    assert valid.min() == pytest.approx(1.83, abs=1e-6)
    assert valid.max() == pytest.approx(7.51, abs=1e-6)
    assert (valid > -1).all()                        # -3.4e38 NoData became NaN
    assert_on_master_grid(prof)


def test_polygon_mask_uses_cell_centres():
    from shapely.geometry import box
    from src.grid import polygon_mask, cell_center
    x0, y0 = cell_center(10, 20)                       # centre of cell (10, 20)
    # a box covering the centres of cells (10..11, 20..22) and only part of their neighbours
    m = polygon_mask([box(x0 - 10, y0 - 110, x0 + 210, y0 + 10)])
    assert m.shape == (config.GRID_HEIGHT, config.GRID_WIDTH)
    assert m.sum() == 6 and m[10:12, 20:23].all()
