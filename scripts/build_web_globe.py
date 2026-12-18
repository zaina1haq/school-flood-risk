"""Build web/static/data/globe.json: the dots of the Earth used by the opening of the website.

Three layers, all as (lat, lon) pairs in int16:
- world:  land points of a Fibonacci sphere (90,000 points), Natural Earth 1:110m land
- region: a 0.08 degree grid over the Eastern Mediterranean, Natural Earth 1:50m land
- fine:   a 0.012 degree grid over the West Bank and Gaza (COD-AB ADM2, already in the project),
          with one bit per point for "inside Nablus Governorate"

Natural Earth is public domain. Download the two land files first, for example:
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_land.geojson
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_land.geojson
Usage:
  python scripts/build_web_globe.py --ne110 ne_110m_land.geojson --ne50 ne_50m_land.geojson
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import shapely
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely.geometry import box

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402

OUT = ROOT / "web" / "static" / "data" / "globe.json"


def mask(geoms, x0, y1, res, w, h):
    return rasterize([(g, 1) for g in geoms], out_shape=(h, w), transform=from_origin(x0, y1, res, res),
                     fill=0, dtype="uint8").astype(bool)


def enc(lat, lon, k=100, lat0=0.0, lon0=0.0):
    a = np.empty(lat.size * 2, dtype="<i2")
    a[0::2] = np.round((lat - lat0) * k)
    a[1::2] = np.round((lon - lon0) * k)
    return base64.b64encode(a.tobytes()).decode()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ne110", required=True)
    ap.add_argument("--ne50", required=True)
    a = ap.parse_args()
    world = gpd.read_file(a.ne110)
    M = mask(world.geometry, -180, 90, 0.25, 1440, 720)
    n = 90000
    i = np.arange(n) + 0.5
    lat = np.degrees(np.arcsin(1 - 2 * i / n))
    lon = (np.degrees(np.pi * (1 + 5 ** 0.5) * i) % 360) - 180
    keep = M[np.clip(((90 - lat) / 0.25).astype(int), 0, 719), np.clip(((lon + 180) / 0.25).astype(int), 0, 1439)]
    inreg = (lon > 26) & (lon < 44) & (lat > 25) & (lat < 39)
    wl, wo = lat[keep & ~inreg], lon[keep & ~inreg]

    reg = gpd.read_file(a.ne50).clip(box(20, 20, 50, 45))
    res = 0.08
    xs, ys = np.arange(26 + res / 2, 44, res), np.arange(25 + res / 2, 39, res)
    RM = mask(reg.geometry, 26, 39, res, xs.size, ys.size)
    gy, gx = np.meshgrid(ys[::-1], xs, indexing="ij")
    rl, ro = gy[RM], gx[RM]

    adm = gpd.read_file(config.BOUNDARIES_ADM2_PATH).to_crs(4326)
    pal = adm[~adm.adm2_name.str.contains("Latrun")]
    fres = 0.012
    fx, fy = np.arange(34.2, 35.65, fres), np.arange(31.2, 32.6, fres)
    FM = mask(pal.geometry, 34.2, 32.6, fres, fx.size, fy.size)
    NB = mask(pal[pal.adm2_pcode == config.NABLUS_ADM2_PCODE].geometry, 34.2, 32.6, fres, fx.size, fy.size)
    fyy, fxx = np.meshgrid(fy[::-1], fx, indexing="ij")
    fl, fo, fn = fyy[FM], fxx[FM], NB[FM]
    inside = shapely.contains_xy(pal.union_all().buffer(0.02), ro, rl)
    rl, ro = rl[~inside], ro[~inside]
    cen = pal.loc[pal.adm2_pcode == config.NABLUS_ADM2_PCODE].geometry.iloc[0].centroid
    lat0, lon0 = 32.0, 35.0
    data = {"world": enc(wl, wo), "region": enc(rl, ro), "fine": enc(fl, fo, 1000, lat0, lon0),
            "fineNablus": base64.b64encode(np.packbits(fn).tobytes()).decode(), "nFine": int(fl.size),
            "origin": [lat0, lon0], "nablus": [round(cen.y, 4), round(cen.x, 4)],
            "sources": ["Natural Earth 1:110m and 1:50m land (public domain)", "COD-AB ADM2 boundaries"]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"{OUT}: world {wl.size}, region {rl.size}, fine {fl.size} ({int(fn.sum())} in Nablus)")


if __name__ == "__main__":
    main()
