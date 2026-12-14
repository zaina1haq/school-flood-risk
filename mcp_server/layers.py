"""Shared spatial helpers for the area tools (MCP Part A, step A5).

G1 - distance from schools: `school_distance_mask(d)` = the cells whose centre is within d metres
     of the centre of ANY school's cell (union, so a cell near two schools is counted once; same
     cell-centre rule and exact distance as I2, decision A3). Schools = the primary MoE layer (T6),
     which covers Nablus Governorate only.
G2 - map geometry: `cell_polygons(codes, mask)` dissolves 100 m cells with the same code into
     polygons (exact cell edges, EPSG:4326 for GeoJSON). A size limit protects the agent and the
     web page: above MAX_GEOMETRY_VERTICES the tool answers `too_large` and suggests a smaller area.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from src import config
from src.grid import master_profile
from src.schools import window_offsets
from mcp_server import data

MAX_GEOMETRY_VERTICES = 50000      # Nablus Governorate FHI classes need ~24,500; the whole West Bank ~222,000
SCHOOL_DISTANCE_MAX_M = 5000.0     # input check only (not a hazard distance)
COORD_DECIMALS = 6                 # ~0.1 m in EPSG:4326


class TooLarge(Exception):
    def __init__(self, vertices):
        super().__init__(f"{vertices} vertices")
        self.vertices = vertices


def check_school_distance(d):
    """Validate `school_distance_m` (must be given explicitly; never assumed)."""
    from mcp_server.areas import AreaError, _number
    v = _number(d, "school_distance_m")
    if not 0 < v <= SCHOOL_DISTANCE_MAX_M:
        raise AreaError("invalid_input", f"school_distance_m must be more than 0 and at most {SCHOOL_DISTANCE_MAX_M:g} m.",
                        f"المسافة من المدارس يجب أن تكون أكبر من 0 وألا تتجاوز {SCHOOL_DISTANCE_MAX_M:g} م.",
                        details={"school_distance_m": v})
    return v


@lru_cache(maxsize=8)
def school_distance_mask(distance_m: float) -> np.ndarray:
    """Union of the cells within `distance_m` of each school's cell centre (read-only array)."""
    s = data.schools()
    rows = s["row"].to_numpy(dtype="int64")
    cols = s["col"].to_numpy(dtype="int64")
    dr, dc = window_offsets(distance_m)
    r = (rows[:, None] + dr[None, :]).ravel()
    c = (cols[:, None] + dc[None, :]).ravel()
    keep = (rows[:, None] >= 0).repeat(len(dr), axis=1).ravel()
    keep &= (r >= 0) & (r < config.GRID_HEIGHT) & (c >= 0) & (c < config.GRID_WIDTH)
    m = np.zeros((config.GRID_HEIGHT, config.GRID_WIDTH), dtype=bool)
    m[r[keep], c[keep]] = True
    m.flags.writeable = False
    return m


def cell_polygons(codes: np.ndarray, mask: np.ndarray, max_vertices: int = MAX_GEOMETRY_VERTICES) -> list:
    """Dissolve cells (mask & codes > 0) by code into GeoJSON features (EPSG:4326).

    Raises TooLarge when the result would have more than `max_vertices` vertices.
    """
    from rasterio import features
    from rasterio.transform import Affine
    from mcp_server.areas import _tf
    sel = mask & (codes > 0)
    if not sel.any():
        return []
    rows, cols = np.nonzero(sel)
    r0, r1, c0, c1 = rows.min(), rows.max() + 1, cols.min(), cols.max() + 1
    sub = np.where(sel[r0:r1, c0:c1], codes[r0:r1, c0:c1], 0).astype("int32")
    transform = master_profile()["transform"] @ Affine.translation(c0, r0)
    shapes = list(features.shapes(sub, mask=sub > 0, transform=transform))
    n = sum(sum(len(ring) for ring in geom["coordinates"]) for geom, _ in shapes)
    if n > max_vertices:
        raise TooLarge(n)
    tf = _tf(False)
    feats = []
    for geom, value in shapes:
        rings = []
        for ring in geom["coordinates"]:
            xy = np.asarray(ring)
            lon, lat = tf.transform(xy[:, 0], xy[:, 1])
            rings.append(np.round(np.column_stack([lon, lat]), COORD_DECIMALS).tolist())
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": rings},
                      "properties": {"code": int(value)}})
    return feats


def too_large_error(tool, exc: TooLarge, query, what_en, what_ar):
    from mcp_server.responses import error
    return error(tool, "too_large",
                 f"The {what_en} for this area would have {exc.vertices:,} vertices (limit {MAX_GEOMETRY_VERTICES:,}). "
                 "Choose a smaller area (e.g. one governorate) or ask without the map geometry.",
                 f"{what_ar} لهذه المنطقة كبيرة جدًا ({exc.vertices:,} نقطة، والحد {MAX_GEOMETRY_VERTICES:,}). "
                 "اختر منطقة أصغر (مثل محافظة واحدة) أو اطلب النتائج بدون خريطة.",
                 query=query, details={"vertices": exc.vertices, "limit": MAX_GEOMETRY_VERTICES})
