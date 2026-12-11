"""Shared test settings.

Tests marked @pytest.mark.data need the rasters in data/raw/wb_FHI/.
They are skipped (not failed) on a machine without the data.
"""
import pytest

from src import config


@pytest.fixture(autouse=True)
def _skip_without_data(request):
    if request.node.get_closest_marker("data") and not (
        config.FHI_PATH.exists() and config.S_PATH.exists()
    ):
        pytest.skip("rasters not found in data/raw/wb_FHI")
