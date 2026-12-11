"""Step 0.3: the constants in src/config.py match the decisions and the real rasters."""
import pytest
import rasterio

from src import config


def test_decided_constants():
    assert config.CRS == "EPSG:28191"
    assert config.FHI_BREAKS == (3.77, 4.63, 5.13, 5.65)          # T2
    assert list(config.FHI_LABELS) == [0, 1, 2, 3, 4, 5]
    assert config.IA_RATIO == 0.2                                 # T4
    assert config.RAIN_MODEL == "ecmwf_ifs"                       # T7
    assert config.RAIN_TIMEZONE == "Asia/Hebron"                  # T11 (replaces A1)
    assert config.I2_RADII_M == (250, 500)                        # T3 (no 100 m)
    assert config.COVERAGE_MIN < config.COVERAGE_OK               # A4


@pytest.mark.data
@pytest.mark.parametrize("path", [config.S_PATH, config.FHI_PATH])
def test_master_grid_matches_rasters(path):
    with rasterio.open(path) as src:
        assert (src.width, src.height) == (config.GRID_WIDTH, config.GRID_HEIGHT)
        assert src.res == (config.CELL_SIZE, config.CELL_SIZE)
        assert src.bounds.left == pytest.approx(config.GRID_LEFT)
        assert src.bounds.top == pytest.approx(config.GRID_TOP)
