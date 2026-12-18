"""Shared, tested code for Sayl, the flood screening project for Nablus schools.

Environment fix (found in Step 1.1): a PostgreSQL/PostGIS installation can set the
Windows variables PROJ_LIB / PROJ_DATA / GDAL_DATA to its own, older copies of the
PROJ and GDAL data. rasterio and pyproj then fail to look up EPSG:28191
("proj.db ... DATABASE.LAYOUT.VERSION.MINOR = 2 whereas a number >= 6 is expected").

For this Python process only, we drop those variables when they point outside our
virtual environment, so rasterio and pyproj use the data files bundled with them.
Nothing on the computer is changed; PostGIS keeps working.

Important: import `src` (or any `src.*` module) BEFORE importing rasterio/pyproj.
"""
import os
import sys

_VENV = os.path.normcase(os.path.abspath(sys.prefix))

for _var in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    _value = os.environ.get(_var)
    if _value and not os.path.normcase(os.path.abspath(_value)).startswith(_VENV):
        os.environ.pop(_var)
