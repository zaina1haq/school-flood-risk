"""Compare PostGIS with the references calculated by QGIS (docs/DATABASE.md section 9).

    .venv\\Scripts\\python scripts\\compare_postgis_qgis.py <output.json of scripts/qgis_reference.py>

Reads the database as sfr_reader. Also uses the layers saved in the QGIS validation (docs/QGIS_VALIDATION.md), when they are present.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401
import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402
import shapely  # noqa: E402

from mcp_server.vector_store import SQL_NEAR, SQL_POLYGON, _PostGIS  # noqa: E402
from src import config  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
q = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
db = _PostGIS()._connect()
rows = lambda sql, p=None: db.execute(sql, p).fetchall()
failed = 0


def show(name, ok, detail):
    global failed
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")


ids = sorted(q["coordinates"])
xy = {i: (x, y) for i, x, y in rows("SELECT school_id, ST_X(geom), ST_Y(geom) FROM sfr.school")}
show("school identities and coordinates", xy == {i: tuple(c) for i, c in q["coordinates"].items()}, f"{len(xy)} of {len(ids)} identical")

d = {(a, b): m for a, b, m in rows("SELECT a.school_id, b.school_id, ST_Distance(a.geom, b.geom) FROM sfr.school a CROSS JOIN sfr.school b")}
diff = max(abs(d[i, j] - m) for i in ids for j, m in zip(ids, q["distances"][i]))
show("distances between all pairs of schools", len(d) == len(ids) ** 2 and diff < 1e-6, f"{len(d)} distances, largest difference {diff:.1e} m")

n = bad = 0
for i in ids:
    for r in (250, 500, 800, 1000, 5000):
        want = {j for j, m in zip(ids, q["distances"][i]) if m <= r + 1e-9}
        got = {x[0] for x in rows(SQL_NEAR, {"x": xy[i][0], "y": xy[i][1], "r": r + 1e-9})}
        n, bad = n + 1, bad + (got != want)
show("ST_DWithin against the QGIS distances", bad == 0, f"{n} circles, {bad} different")

n = bad = 0
for key, want in q["extract_within_distance"].items():
    i, r = key.split("|")
    got = [x[0] for x in rows("SELECT b.school_id FROM sfr.school a JOIN sfr.school b ON ST_DWithin(a.geom, b.geom, %s) WHERE a.school_id = %s ORDER BY 1", (float(r), i))]
    n, bad = n + 1, bad + (got != want)
show("ST_DWithin against the QGIS tool 'Extract within distance'", bad == 0, f"{n} selections, {bad} different")

for name, key in (("governorate", "pcode"), ("locality", "loc_code")):
    want = {k: sorted(v) for k, v in q[name.replace("y", "ies") if name == "locality" else name + "s"].items()}
    for pred in ("ST_Covers", "ST_Intersects"):
        got = dict(rows(f"SELECT g.{key}, array_agg(s.school_id ORDER BY s.school_id) FROM sfr.{name} g JOIN sfr.school s ON {pred}(g.geom, s.geom) GROUP BY 1"))
        show(f"schools per {name}, {pred}, against QGIS 'intersect'", got == want, f"{len(got)} polygons with schools, {sum(map(len, got.values()))} schools")
    area = dict(rows(f"SELECT {key}, ST_Area(geom) FROM sfr.{name}"))
    rel = max(abs(area[k] / v - 1) for k, v in q[name + "_area_m2"].items())
    show(f"area of every {name} polygon", len(area) == len(q[name + "_area_m2"]) and rel < 1e-9, f"{len(area)} polygons, largest relative difference {rel:.1e}")

P = config.DATA_PROCESSED
if (P / "QGIS_schools_sampled.gpkg").exists():
    g = gpd.read_file(P / "QGIS_schools_sampled.gpkg")
    show("layer saved in QGIS on 13 Dec (schools)", xy == {i: (p.x, p.y) for i, p in zip(g.school_id, g.geometry)}, f"{len(g)} points identical")
    c = gpd.read_file(P / "QGIS_school_pixel_centres.gpkg").geometry
    centre, pts = "ST_SetSRID(ST_MakePoint(174211.0, 180788.375), 28191)", shapely.to_wkb(shapely.MultiPoint(list(c)))
    count = lambda cond: rows(f"SELECT count(*) FROM ST_Dump(ST_GeomFromWKB(%(w)s, 28191)) p WHERE {cond}", {"w": pts})[0][0]
    got = (count(f"ST_DWithin(p.geom, {centre}, 250)"), count(f"ST_DWithin(p.geom, {centre}, 500)"))
    show("cell centres around NBL-1145 by exact distance (QGIS, 13 Dec: 21 and 81)", got == (21, 81), got)
    b = gpd.read_file(P / "QGIS_buffer_500m.gpkg").geometry[0]
    inside = tuple(rows(f"SELECT count(*) FROM ST_Dump(ST_GeomFromWKB(%(w)s, 28191)) p WHERE {f}(ST_GeomFromWKB(%(b)s, 28191), p.geom)", {"w": pts, "b": shapely.to_wkb(b)})[0][0]
                   for f in ("ST_Contains", "ST_Covers"))
    show("the same centres in the 500 m buffer POLYGON of QGIS, without and with its edge (QGIS, 13 Dec: 69 and 73, not 81)", inside == (69, 73), inside)
print(f"QGIS {q['qgis']} (GEOS {q['geos']}); PostGIS", rows("SELECT postgis_full_version()")[0][0][:150])
sys.exit(1 if failed else 0)
