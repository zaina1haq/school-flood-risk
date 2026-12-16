-- Demonstration queries for pgAdmin (database school_flood_risk, schema sfr). Read-only; run them one at a time.
-- Expected results are written above each query. Distances are metres in EPSG:28191.

-- 1. What is in the database, and from which file (with its checksum)?
SELECT f.file_key, f.n_rows, s.name AS source, s.licence, f.file_name, left(f.sha256, 12) AS sha256, f.loaded_utc
FROM sfr.import_file f LEFT JOIN sfr.data_source s USING (source_key) ORDER BY f.file_key;

-- 2. Distance: schools within 800 m of Balata camp, nearest first. Expected: 11 schools, the same as the assistant.
SELECT s.school_id, coalesce(s.name_ar, s.name_en) AS school, round(ST_Distance(s.geom, p.geom)::numeric, 1) AS metres
FROM sfr.place p JOIN sfr.school s ON ST_DWithin(s.geom, p.geom, 800)
WHERE p.place_id = 'pcbs:11150960' ORDER BY metres;

-- 3. Point in polygon: schools per governorate boundary. Expected: Nablus 323.
SELECT g.name_en, g.name_ar, count(*) AS schools
FROM sfr.governorate g JOIN sfr.school s ON ST_Covers(g.geom, s.geom) GROUP BY g.name_en, g.name_ar;

-- 4. Spatial join and aggregation: the ten localities with most schools of the 2015 list.
SELECT l.loc_code, l.name_ar, l.name_en, count(*) AS schools
FROM sfr.locality l JOIN sfr.school s ON ST_Covers(l.geom, s.geom)
GROUP BY l.loc_code ORDER BY schools DESC, l.loc_code LIMIT 10;

-- 5. Map: click the map button on the geom column in pgAdmin. Nablus localities, coloured by nothing: only their shape.
--    ST_Transform is used for drawing only; every calculation stays in EPSG:28191.
SELECT loc_code, name_ar, ST_Transform(geom, 4326) AS geom FROM sfr.locality WHERE gov_code = '1115';

-- 6. Map: the three schools within 1 km of Sebastia as points, with the circle (4 rows).
WITH p AS (SELECT geom FROM sfr.place WHERE place_id = 'gn:282108')
SELECT s.school_id AS label, ST_Transform(s.geom, 4326) AS geom FROM sfr.school s, p WHERE ST_DWithin(s.geom, p.geom, 1000)
UNION ALL SELECT '1 km', ST_Transform(ST_Buffer(geom, 1000, 64), 4326) FROM p;

-- 7. Overlay: share of each locality within 500 m of a school. A map measure of distance, not a risk.
SELECT l.name_ar, round((100 * ST_Area(ST_Intersection(l.geom, b.geom)) / ST_Area(l.geom))::numeric, 1) AS pct_within_500_m
FROM sfr.locality l, (SELECT ST_Union(ST_Buffer(geom, 500, 64)) AS geom FROM sfr.school) b
WHERE l.gov_code = '1115' ORDER BY pct_within_500_m DESC;

-- 8. Nearest neighbour with the index operator <->: the nearest other school of five schools.
SELECT a.school_id, n.school_id AS nearest, round(ST_Distance(a.geom, n.geom)::numeric, 1) AS metres
FROM (SELECT * FROM sfr.school ORDER BY school_id LIMIT 5) a
CROSS JOIN LATERAL (SELECT * FROM sfr.school b WHERE b.school_id <> a.school_id ORDER BY b.geom <-> a.geom LIMIT 1) n;

-- 9. The spatial index at work: the plan names place_geom_gist.
EXPLAIN ANALYZE SELECT count(*) FROM sfr.place
WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(176508.6, 171829.3), 28191), 2000);

-- 10. Unknown is not zero: six localities have no verified location; their geometry is NULL and nothing is calculated for them.
SELECT place_id, name_ar, location_method, geom IS NULL AS location_unknown FROM sfr.place WHERE kind = 'locality' AND geom IS NULL;

-- 11. Which forecast runs are on this computer (metadata only; the rain and runoff grids are GeoTIFF files).
SELECT run_id, forecast_day, model_run_utc, published_utc, runoff_file FROM sfr.forecast_run ORDER BY forecast_day, model_run_utc;

-- 12. The server's role can only read. Expected: select = true, the others = false.
SELECT has_table_privilege('sfr_reader', 'sfr.school', 'SELECT') AS "select", has_table_privilege('sfr_reader', 'sfr.school', 'INSERT') AS "insert",
       has_table_privilege('sfr_reader', 'sfr.school', 'UPDATE') AS "update", has_table_privilege('sfr_reader', 'sfr.school', 'DELETE') AS "delete",
       has_schema_privilege('sfr_reader', 'sfr', 'CREATE') AS "create";
