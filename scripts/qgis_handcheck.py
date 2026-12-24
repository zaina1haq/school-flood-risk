"""Hand check of the school indicators in QGIS: five schools, 80 mm scenario, checked with QGIS's own tools.

Run inside QGIS (Plugins > Python Console), with the repository folder as ROOT:
    exec(open(r"<repo>/scripts/qgis_handcheck.py", encoding="utf-8").read())

Python (src/schools.py) computed the expected values in
results/school_screening_handcheck_TEST_uniform80.csv. Here QGIS recomputes them independently:
- I1: the raster value at the school point (QGIS raster provider), for S, R, Q, FHI and the FHI class;
  Ia = 0.2 S and Q = SCS-CN from R and S.
- I2: QGIS Zonal Statistics (count, mean, max of Q) inside a circle around the centre of the school's
  cell. Zonal Statistics counts the cells whose centre is inside the polygon, which is rule A3.
  The circle radius is 250 / 500 m + 1 m, so cells exactly at 500 m are included (the next cells are
  at 283 m and 510 m, so nothing else is added).
Writes results/qgis_handcheck_TEST_uniform80.csv and adds the layers to the map for a visual look.
"""
import csv
import os

import processing
from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsGeometry, QgsPointXY, QgsProject,
                       QgsRasterLayer, QgsVectorLayer)

ROOT = globals().get("ROOT") or os.getcwd()   # set ROOT to the repository folder before exec(), or start QGIS there
CRS = QgsCoordinateReferenceSystem("EPSG:28191")
LEFT, TOP, CELL = 138561.0, 217338.375, 100.0
TOL = 1e-3

def raster(rel, name):
    lyr = QgsRasterLayer(os.path.join(ROOT, rel), name)
    assert lyr.isValid(), rel
    lyr.setCrs(CRS)                                   # the original rasters carry no EPSG code
    QgsProject.instance().addMapLayer(lyr)
    return lyr

def value(lyr, x, y):
    v, ok = lyr.dataProvider().sample(QgsPointXY(x, y), 1)
    return v if ok else float("nan")

S = raster(r"data\raw\wb_FHI\wb_S.tif", "S (wb_S.tif)")
F = raster(r"data\raw\wb_FHI\wb_fhi.tif", "FHI (wb_fhi.tif)")
FC = raster(r"data\processed\fhi\wb_fhi_class.tif", "FHI class")
R = raster(r"data\processed\runoff\TEST_wb_R_uniform80.tif", "R 80 mm (scenario)")
Q = raster(r"data\processed\runoff\TEST_wb_Q_uniform80.tif", "Q 80 mm (scenario)")

with open(os.path.join(ROOT, r"results\school_screening_handcheck_TEST_uniform80.csv"), encoding="utf-8-sig") as f:
    expected = list(csv.DictReader(f))

circles = QgsVectorLayer("Polygon?crs=EPSG:28191&field=school_id:string&field=radius:integer", "I2 circles", "memory")
feats = []
for e in expected:
    row, col = int(e["row"]), int(e["col"])
    cx, cy = LEFT + (col + 0.5) * CELL, TOP - (row + 0.5) * CELL
    for r_m in (250, 500):
        ft = QgsFeature(circles.fields())
        ft.setAttributes([e["school_id"], r_m])
        ft.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(cx, cy)).buffer(r_m + 1.0, 90))
        feats.append(ft)
circles.dataProvider().addFeatures(feats)
zs = processing.run("native:zonalstatisticsfb", {"INPUT": circles, "INPUT_RASTER": Q, "RASTER_BAND": 1,
                                                 "COLUMN_PREFIX": "q_", "STATISTICS": [0, 2, 6],
                                                 "OUTPUT": "memory:"})["OUTPUT"]
i2 = {(ft["school_id"], ft["radius"]): (ft["q_count"], ft["q_mean"], ft["q_max"]) for ft in zs.getFeatures()}

rows = []
def check(sid, name, py, qg):
    ok = abs(float(py) - float(qg)) <= TOL * max(1.0, abs(float(py)))
    rows.append([sid, name, float(py), float(qg), "OK" if ok else "DIFFERENT"])

for e in expected:
    sid, x, y = e["school_id"], float(e["x"]), float(e["y"])
    s, r = value(S, x, y), value(R, x, y)
    ia = 0.2 * s
    q_scs = (r - ia) ** 2 / (r + 0.8 * s) if r > ia else 0.0
    check(sid, "S_mm", e["S_mm"], s)
    check(sid, "R_mm", e["R_mm"], r)
    check(sid, "Ia_mm", e["Ia_mm"], ia)
    check(sid, "Q_mm (raster)", e["Q_mm"], value(Q, x, y))
    check(sid, "Q_mm (SCS-CN in QGIS)", e["Q_mm"], q_scs)
    check(sid, "fhi (2 dp)", e["fhi"], round(value(F, x, y), 2))
    check(sid, "fhi_class", e["fhi_class"], value(FC, x, y))
    for r_m in (250, 500):
        n, mean, mx = i2[(sid, r_m)]
        check(sid, f"n_valid_{r_m}", e[f"n_valid_{r_m}"], n)
        check(sid, f"Q_mean_{r_m}", e[f"Q_mean_{r_m}"], mean)
        if f"Q_max_{r_m}" in e:
            check(sid, f"Q_max_{r_m}", e[f"Q_max_{r_m}"], mx)

out = os.path.join(ROOT, r"results\qgis_handcheck_TEST_uniform80.csv")
with open(out, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["school_id", "check", "python_value", "qgis_value", "result"])
    w.writerows(rows)

schools = QgsVectorLayer(os.path.join(ROOT, r"data\processed\schools_primary_moe2015.gpkg") + "|layername=schools",
                         "Schools (MoE 2015)", "ogr")
QgsProject.instance().addMapLayer(zs)
zs.setName("I2 circles (zonal stats)")
QgsProject.instance().addMapLayer(schools)
n_bad = sum(r[4] != "OK" for r in rows)
print(f"{len(rows)} checks on {len(expected)} schools: {len(rows) - n_bad} OK, {n_bad} DIFFERENT")
for r in rows:
    if r[4] != "OK":
        print("DIFFERENT:", r)
print("written", out)
