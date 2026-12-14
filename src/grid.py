"""Reading rasters and working with the master grid (Step 1.1).

The master grid is the grid of wb_S.tif (team decision T8): 653 x 1338 cells of
100 m, EPSG:28191. Every raster we use or create must sit on exactly this grid.

Why this module exists:
- The input files only carry a LOCAL_CS, so the CRS must be assigned by us.
- NoData is stored as special numbers (-3.4e38 in FHI, 65535 in S). Turning them
  into NaN once, here, means no later step can mistake NoData for a real value
  (team decision T5: NoData is never zero, never filled).
- uint16 S values must become floats before any arithmetic.
"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.crs import CRS as RioCRS
from rasterio.transform import Affine

from src import config


def checked_crs(file_crs, path="raster") -> RioCRS:
    """The CRS to use for a raster read from disk (finding F10.6, 15 Dec).

    - no CRS, or only a local / engineering CRS (LOCAL_CS, as in the original wb_FH files, T8):
      EPSG:28191 is ASSIGNED. This is the documented exception for the source rasters.
    - EPSG:28191: kept.
    - any other real CRS (e.g. EPSG:4326): ValueError. A raster in another CRS must never be
      relabelled as EPSG:28191, because its cells would then be in the wrong place.
    """
    master = RioCRS.from_string(config.CRS)
    if file_crs is None:
        return master
    crs = RioCRS.from_user_input(file_crs)
    if crs == master or crs.to_epsg() == master.to_epsg():
        return master
    if not crs.is_geographic and not crs.is_projected:      # LOCAL_CS / engineering CRS
        return master
    raise ValueError(f"{path}: CRS {crs.to_string()} is not {config.CRS}; refusing to relabel it")


def read_raster(path) -> tuple[np.ndarray, dict]:
    """Read band 1 of a raster on the master grid.

    Returns
    -------
    values : float64 array, NoData cells = NaN
    profile : rasterio profile with the CRS set to EPSG:28191 (see `checked_crs`: assigned only
              when the file has no real CRS; a file in another CRS raises ValueError)
    """
    with rasterio.open(path) as src:
        crs = checked_crs(src.crs, path)
        values = src.read(1, masked=True).astype("float64").filled(np.nan)
        profile = src.profile.copy()
    profile["crs"] = crs
    return values, profile


def raster_profile(path) -> dict:
    """Profile of a raster without reading its values (same CRS rule as `read_raster`)."""
    with rasterio.open(path) as src:
        profile = src.profile.copy()
        profile["crs"] = checked_crs(src.crs, path)
    return profile


def master_profile() -> dict:
    """Profile for writing new float rasters on the master grid (NaN = NoData)."""
    return {
        "driver": "GTiff",
        "width": config.GRID_WIDTH,
        "height": config.GRID_HEIGHT,
        "count": 1,
        "dtype": "float32",
        "nodata": np.nan,
        "crs": RioCRS.from_string(config.CRS),
        "transform": Affine(config.CELL_SIZE, 0.0, config.GRID_LEFT,
                            0.0, -config.CELL_SIZE, config.GRID_TOP),
        "compress": "deflate",
    }


def assert_on_master_grid(profile: dict) -> None:
    """Raise ValueError if a raster is not exactly on the master grid."""
    m = master_profile()
    problems = []
    if (profile["width"], profile["height"]) != (m["width"], m["height"]):
        problems.append(f"size {profile['width']}x{profile['height']} != {m['width']}x{m['height']}")
    if not profile["transform"].almost_equals(m["transform"], precision=1e-6):
        problems.append(f"transform {tuple(profile['transform'])[:6]} != {tuple(m['transform'])[:6]}")
    crs = profile.get("crs")
    if crs is None or RioCRS.from_user_input(crs) != m["crs"]:
        problems.append(f"CRS {crs} != {config.CRS}")
    if problems:
        raise ValueError("Raster is not on the master grid: " + "; ".join(problems))


def cell_of(x, y):
    """Row and column of the master-grid cell that contains point(s) x, y (EPSG:28191).

    Works for single numbers or arrays. Points outside the grid get row = col = -1.
    """
    x = np.asarray(x, dtype="float64")
    y = np.asarray(y, dtype="float64")
    col = np.floor((x - config.GRID_LEFT) / config.CELL_SIZE).astype("int64")
    row = np.floor((config.GRID_TOP - y) / config.CELL_SIZE).astype("int64")
    outside = (col < 0) | (col >= config.GRID_WIDTH) | (row < 0) | (row >= config.GRID_HEIGHT)
    row = np.where(outside, -1, row)
    col = np.where(outside, -1, col)
    return row, col


def cell_center(row, col):
    """x, y (EPSG:28191) of the centre of cell(s) row, col."""
    row = np.asarray(row, dtype="float64")
    col = np.asarray(col, dtype="float64")
    x = config.GRID_LEFT + (col + 0.5) * config.CELL_SIZE
    y = config.GRID_TOP - (row + 0.5) * config.CELL_SIZE
    return x, y


def polygon_mask(geometries):
    """Boolean master-grid array: True for cells whose CENTRE lies inside the polygon(s).

    `geometries` must already be in EPSG:28191 (e.g. a GeoSeries `.to_crs(config.CRS)`).
    The centre rule is the same one I2 uses for buffers (A3).
    """
    from rasterio import features
    m = master_profile()
    return features.rasterize(((g, 1) for g in geometries), out_shape=(m["height"], m["width"]),
                              transform=m["transform"], fill=0, all_touched=False, dtype="uint8").astype(bool)
