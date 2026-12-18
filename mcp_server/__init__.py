"""MCP server for Sayl, the flood screening tool for Nablus schools (read-only). See docs/MCP_TOOLS.md.

`src` is imported first on purpose: its __init__ removes PostGIS PROJ/GDAL paths from this
process's environment before rasterio or pyproj are loaded (environment fix of Step 1.1).
"""
import src  # noqa: F401  (must stay the first import)
