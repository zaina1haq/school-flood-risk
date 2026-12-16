"""Independent spatial reference made by QGIS itself, to compare with PostGIS (docs/DATABASE.md section 9).

Run with the Python of QGIS, never with the project environment (the two GDAL/PROJ installations stay apart):

    <OSGeo4W>\\bin\\python-qgis.bat scripts\\qgis_reference.py <output.json>

It reads only the original data files, imports nothing from this project, and does not know the database. QGIS itself
reprojects the COD-AB governorates, measures the distances and runs its own processing tools.
"""
import json
import sys
from pathlib import Path

from qgis.core import (Qgis, QgsApplication, QgsCoordinateReferenceSystem, QgsVectorLayer)

ROOT = Path(__file__).resolve().parents[1]
QgsApplication.setPrefixPath(QgsApplication.prefixPath(), True)
app = QgsApplication([], False)
app.initQgis()
sys.path.append(str(Path(QgsApplication.pkgDataPath()) / "python" / "plugins"))
import processing  # noqa: E402
from processing.core.Processing import Processing  # noqa: E402

Processing.initialize()


def layer(path, name):
    v = QgsVectorLayer(path, name, "ogr")
    assert v.isValid(), path
    return v


def run(alg, **p):
    return processing.run(alg, {**p, "OUTPUT": "memory:"})["OUTPUT"]


P = ROOT / "data" / "processed"
crs = QgsCoordinateReferenceSystem("EPSG:28191")
schools = layer(f"{P / 'schools_primary_moe2015.gpkg'}|layername=schools", "schools")
localities = layer(f"{P / 'pcbs' / 'localities_pcbs.gpkg'}|layername=localities", "localities")
governorates = run("native:reprojectlayer", INPUT=layer(str(ROOT / "data" / "raw" / "boundaries" / "pse_admin2.shp"), "gov"), TARGET_CRS=crs)
assert schools.crs() == crs and localities.crs() == crs

pts = sorted((f["school_id"], f.geometry()) for f in schools.getFeatures())
out = {"qgis": Qgis.QGIS_VERSION, "geos": Qgis.geosVersion(), "n_schools": len(pts),
       "coordinates": {i: [g.asPoint().x(), g.asPoint().y()] for i, g in pts}}
# planar distances between all pairs of schools
out["distances"] = {i: [g.distance(h) for _, h in pts] for i, g in pts}
# schools intersecting each polygon (Extract by location, predicate "intersect": a point on the boundary counts)
for key, polys, field in (("governorates", governorates, "adm2_pcode"), ("localities", localities, "loc_code")):
    out[key] = {}
    joined = run("native:joinattributesbylocation", INPUT=schools, JOIN=polys, PREDICATE=[0], JOIN_FIELDS=[field], METHOD=0, DISCARD_NONMATCHING=True, PREFIX="q_")
    for f in joined.getFeatures():
        out[key].setdefault(f["q_" + field], []).append(f["school_id"])
# the QGIS tool "Extract within distance", for five schools
out["extract_within_distance"] = {}
for i in ("NBL-1001", "NBL-1024", "NBL-1145", "NBL-1200", "NBL-1257"):
    one = run("native:extractbyattribute", INPUT=schools, FIELD="school_id", OPERATOR=0, VALUE=i)
    for r in (500, 1000, 3000):
        got = run("native:extractwithindistance", INPUT=schools, REFERENCE=one, DISTANCE=r)
        out["extract_within_distance"][f"{i}|{r}"] = sorted(f["school_id"] for f in got.getFeatures())
out["governorate_area_m2"] = {f["adm2_pcode"]: f.geometry().area() for f in governorates.getFeatures()}
out["locality_area_m2"] = {f["loc_code"]: f.geometry().area() for f in localities.getFeatures()}
Path(sys.argv[1]).write_text(json.dumps(out), encoding="utf-8")
print("written by QGIS", Qgis.QGIS_VERSION)
