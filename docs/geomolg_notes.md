# GeoMOLG notes (B1) [Basmala, 5 Dec 2026]

**Status:** first look only. The schools layer and the web services were **not inspected** this weekend; to be asked on Sunday.

What we know:

- Public viewer: https://geomolg.ps/L5/index.html?viewer=A3.V1 (geomolg.ps redirects there). Owner: Palestinian Ministry of Local Government.
- Built on Geocortex Essentials over Esri ArcGIS. The ArcGIS REST service addresses are not in the page itself; they only appear in the browser's network requests while the map loads (DevTools → Network → filter `rest/services`).
- Known example of this kind of service, from the course document: `https://service.ramallah-gis.ps/arcgis/rest/services/GEOMOLG/LANDUSE/FeatureServer`.

Questions for Dr. Hijazi:

1. Does GeoMOLG have an official schools layer (with Ministry of Education school codes)? Which service URL and layer ID?
2. May we query it from our MCP server (small queries), and is bulk download allowed? Any login or terms of use?
3. Which CRS and `maxRecordCount` do the services use?

Next step after Sunday: open the viewer with DevTools, copy the MapServer/FeatureServer URL, check `?f=pjson`, and test a 5-record query (`where=1=1&outFields=*&resultRecordCount=5&f=geojson`).
