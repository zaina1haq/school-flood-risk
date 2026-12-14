"""Map overlay for the interface (Step 9.2): the FHI class raster as a coloured PNG for Leaflet.

Usage:  python scripts/make_ui_overlays.py

Leaflet stretches an image linearly between its corner coordinates on a Web Mercator map, so the raster is
warped to EPSG:3857 (nearest neighbour, classes unchanged) and its corners are given in lon/lat.
Writes data/processed/ui/fhi_class_3857.png and fhi_class_3857.json (bounds, colours, source).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402  (first: PROJ paths)

import rasterio  # noqa: E402
from PIL import Image  # noqa: E402
from rasterio.warp import Resampling, calculate_default_transform, reproject, transform_bounds  # noqa: E402

COLORS = {1: "#1a9641", 2: "#a6d96a", 3: "#ffffbf", 4: "#fdae61", 5: "#d7191c"}   # wb_fhi_class.qml
SRC = config.DATA_PROCESSED / "fhi" / "wb_fhi_class.tif"
OUT = config.DATA_PROCESSED / "ui"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    with rasterio.open(SRC) as src:
        data = src.read(1)
        src_crs = rasterio.crs.CRS.from_string(config.CRS)          # the file carries no usable CRS
        dst_crs = "EPSG:3857"
        transform, w, h = calculate_default_transform(src_crs, dst_crs, src.width, src.height, *src.bounds,
                                                      resolution=100)
        out = np.zeros((h, w), dtype="uint8")
        reproject(data, out, src_transform=src.transform, src_crs=src_crs, dst_transform=transform,
                  dst_crs=dst_crs, resampling=Resampling.nearest, src_nodata=0, dst_nodata=0)
    rgba = np.zeros((h, w, 4), dtype="uint8")
    for k, hexc in COLORS.items():
        rgba[out == k] = [int(hexc[i:i + 2], 16) for i in (1, 3, 5)] + [255]
    Image.fromarray(rgba, "RGBA").save(OUT / "fhi_class_3857.png")
    left, bottom, right, top = rasterio.transform.array_bounds(h, w, transform)
    west, south, east, north = transform_bounds(dst_crs, "EPSG:4326", left, bottom, right, top)
    meta = {"bounds_latlon": [[south, west], [north, east]], "crs_image": "EPSG:3857", "size_px": [w, h],
            "classes": {str(k): c for k, c in COLORS.items()},
            "labels_ar": {"1": "منخفض جداً", "2": "منخفض", "3": "متوسط", "4": "مرتفع", "5": "مرتفع جداً"},
            "source": "wb_fhi_class.tif (FHI, Shadeed 2019; classes T2)"}
    (OUT / "fhi_class_3857.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
