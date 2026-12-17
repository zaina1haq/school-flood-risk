# PostgreSQL, PostGIS and pgvector: integration plan

> **What was built is described in `docs/DATABASE.md`.** This file is the plan it started from; section 4.2 (`rag`) is still the current proposal. Differences: see the log in `docs/DATABASE.md`.

**Status: PLAN. Zaina approved the PostGIS part on 16 Dec 2026; the `rag` schema needs the agreement of Basmala. At this date no database, role, table or extension was created, nobody logged in to PostgreSQL, and no project code was changed for this plan.**
Written for Zaina and Basmala, and as material for questions at the discussion.

## 1. What is proposed

One database, `school_flood_risk`, with two schemas that can be built and tested independently:

| Schema | Content | Owner | Replaces |
| --- | --- | --- | --- |
| `sfr` (PostGIS) | schools, governorates, PCBS localities, place names, PCBS values, crosswalk, list of forecast runs | Zaina | school selection inside `schools_near` and `schools_in_area` |
| `rag` (pgvector) | documents, passages, embedding vectors, record of each index build | Basmala | the vector part of the search in `src/rag.py` |

- **Rasters (FHI, S, rain, runoff) stay GeoTIFF files.** They are whole-grid calculations already validated against QGIS. `postgis_raster` would add risk and no benefit here.
- **The files stay the source of truth.** The database is a copy that one command can rebuild. Each laptop has its own local copy; nothing is shared over a network.
- **The 13 MCP tools, their inputs and outputs, the H9 contract, the methodology and the forecast process do not change.** Only the place where rows are read from changes, behind a setting.
- If the database is off, the tools use the files and say so in `technical`. The demonstration therefore does not depend on one more service.
- The language model never writes SQL. All queries are fixed and their values are bound parameters.

## 2. What was found on Zaina's computer

| Item | Finding | Consequence |
| --- | --- | --- |
| PostgreSQL | 17.11, running on port 5432 | ready |
| PostGIS | 3.5.3 is installed | ready |
| **pgvector** | **not installed**: PostgreSQL has no `vector.control` file | must be added first |
| C++ compiler | Visual Studio 2022 folder exists but is empty; no Windows SDK | pgvector cannot be built here today |
| Docker, conda | not installed | no ready-made database image |
| Python drivers `psycopg`, `pgvector` | not installed in the project environment | two small packages, need approval |
| Disk C | 31 GB free | enough |
| Memory | about 3.0 GB free with the language model loaded | matters for the embedding model, section 8 |

Basmala's computer was not checked.

### Ways to get pgvector

pgvector's own instructions for Windows are to build it with Microsoft's C++ compiler. The ready-made Windows packages of conda-forge (versions 0.8.0 to 0.8.6 were checked) are built for **PostgreSQL 16 and cannot be loaded by version 17**.

| Option | Effort | Assessment |
| --- | --- | --- |
| **A. Build once, use on both laptops** | Install "Visual Studio Build Tools", C++ workload (a download of several GB, administrator rights), build the official pgvector release, copy the result into the PostgreSQL 17 folder | **Recommended.** One of the two laptops builds it; the files can be copied to the other if it also runs PostgreSQL 17 (64-bit) |
| B. Docker image with PostgreSQL and pgvector | Install Docker Desktop and run a second database server | Not recommended: more memory, and PostGIS would need a combined image |
| C. A ready-made `vector.dll` from an unofficial website | Small | Not recommended: unknown code would run inside the database server |
| D. No pgvector: store vectors as `real[]`, calculate in Python | None | Fallback only. Same search results, but it is not a vector database and must not be presented as one |

## 3. Entity-relationship diagram

```mermaid
erDiagram
  data_source ||--o{ governorate : provenance
  data_source ||--o{ locality : provenance
  data_source ||--o{ school : provenance
  data_source ||--o{ place : provenance
  governorate ||--o{ locality : contains
  governorate ||--o{ place : contains
  school ||--|| school_locality : "assigned by"
  locality ||--o{ school_locality : "PCBS locality"
  school ||--o| place : "kind = school"
  locality ||--o{ place : "pcbs_code"
  locality ||--o| locality_crosswalk : "PCBS = MoE"
  indicator ||--o{ indicator_value : has

  index_build ||--o{ document : "read from"
  index_build ||--o{ passage : contains
  document ||--o{ passage : "split into"
  passage ||--|{ passage_window : "embedded as"

  school { text school_id PK
           geometry geom "Point 28191" }
  locality { text loc_code PK
             geometry geom "MultiPolygon 28191" }
  indicator_value { text indicator PK
                    text geography_code PK
                    text period PK
                    numeric value "NULL = not published" }
  index_build { int build_id PK
                text embedding_model
                int dimensions
                boolean is_active }
  passage { int build_id PK
            text chunk_id PK
            text page }
  passage_window { int build_id PK
                   int window_no PK
                   vector embedding }
```

`indicator_value.geography_code` is not a foreign key, because it can be a country, region, governorate or locality. The import checks every code instead. The two schemas have no link: documents and places are different things.

## 4. Schema

### 4.1 `sfr`: vector layers and statistics

All analysis geometry is **EPSG:28191**, like the rest of the project.

| Table | Rows now | Key | Geometry | Source file |
| --- | --- | --- | --- | --- |
| `data_source` | about 8 | `source_key` | no | `mcp_server/responses.py` SOURCES (name, licence, date, file SHA-256) |
| `governorate` | 17 (16 governorates and the polygon "Latrun No Man's Land", kept as in the source; it has no PCBS code) | `pcode` | MultiPolygon | `pse_admin2.shp` |
| `locality` | 613 | `loc_code` | MultiPolygon | `localities_pcbs.gpkg` |
| `school` | 323 | `school_id` | Point | `schools_primary_moe2015.gpkg` |
| `school_locality` | 323 | `school_id` (FK) | no | `school_locality_nablus.csv` |
| `locality_crosswalk` | 613 of 629 rows (the other 16 are governorates, stored as `governorate.pcbs_code`) | `loc_code` (FK) | no | `crosswalk_geography.csv` |
| `place` | 4,079 | `place_id` | Point or null | `gazetteer.csv` |
| `indicator`, `indicator_value` | 8 and 8,221 | `(indicator, geography_code, period)` | no | `pcbs_indicators.csv` |
| `forecast_run` (optional) | one per published run | `run_id, forecast_day` | no | completion manifests |

Main definitions (draft, not executed):

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;      -- only after section 2 is solved; schema sfr does not need it
CREATE SCHEMA sfr;

CREATE TABLE sfr.data_source (
  source_key  text PRIMARY KEY,
  name        text NOT NULL,
  licence     text,
  source_date text,
  file_name   text NOT NULL,
  sha256      char(64) NOT NULL,
  loaded_utc  timestamptz NOT NULL DEFAULT now());

CREATE TABLE sfr.governorate (
  pcode     text PRIMARY KEY,
  pcbs_code text UNIQUE,
  name_en   text NOT NULL,
  name_ar   text,
  source_key text NOT NULL REFERENCES sfr.data_source,
  geom      geometry(MultiPolygon, 28191) NOT NULL CHECK (ST_IsValid(geom)));

CREATE TABLE sfr.locality (
  loc_code  text PRIMARY KEY,
  gov_code  text NOT NULL REFERENCES sfr.governorate (pcbs_code),
  name_ar   text, name_en text, area_km2 numeric,
  source_key text NOT NULL REFERENCES sfr.data_source,
  geom      geometry(MultiPolygon, 28191) NOT NULL CHECK (ST_IsValid(geom)));

CREATE TABLE sfr.school (
  school_id  text PRIMARY KEY CHECK (school_id ~ '^NBL-\d{4}$'),
  source_id  text NOT NULL UNIQUE,
  name_ar    text, name_en text,
  authority_inferred text, directorate text,
  moe_locality_code  text, moe_locality_name text,
  grid_row   int NOT NULL, grid_col int NOT NULL,
  source_key text NOT NULL REFERENCES sfr.data_source,
  geom       geometry(Point, 28191) NOT NULL);

CREATE TABLE sfr.school_locality (
  school_id text PRIMARY KEY REFERENCES sfr.school,
  loc_code  text REFERENCES sfr.locality,
  method    text NOT NULL);

CREATE TABLE sfr.place (
  place_id  text PRIMARY KEY,
  kind      text NOT NULL,
  name_ar   text, name_en text,
  aliases   jsonb NOT NULL DEFAULT '[]',
  gov_pcode text REFERENCES sfr.governorate,
  loc_code  text REFERENCES sfr.locality,   -- gazetteer.csv holds a shorter code (e.g. 10005); the import maps it to loc_code
  school_id text REFERENCES sfr.school,
  source_key text NOT NULL REFERENCES sfr.data_source,
  source_id text,
  geom      geometry(Point, 28191));          -- a named point, never a boundary

CREATE TABLE sfr.indicator (indicator text PRIMARY KEY, label_ar text NOT NULL, label_en text NOT NULL, unit text NOT NULL);
CREATE TABLE sfr.indicator_value (
  indicator text NOT NULL REFERENCES sfr.indicator,
  geography_level text NOT NULL CHECK (geography_level IN ('country','region','governorate','locality')),
  geography_code text NOT NULL,
  period    text NOT NULL,
  value     numeric,                        -- 56 source values are empty: NULL means not published, never 0
  data_type text NOT NULL,
  source_title text NOT NULL, source_url text NOT NULL, accessed date NOT NULL, note text,
  PRIMARY KEY (indicator, geography_code, period));

CREATE INDEX ON sfr.school      USING gist (geom);
CREATE INDEX ON sfr.locality    USING gist (geom);
CREATE INDEX ON sfr.governorate USING gist (geom);
CREATE INDEX ON sfr.place       USING gist (geom);
CREATE INDEX ON sfr.indicator_value (geography_code, indicator);
```

Checked on the current files (16 Dec): `loc_code` is unique and every locality has its governorate; every school locality exists; the key of `indicator_value` has no duplicates; the crosswalk lists exactly the 613 localities. The locality codes of `gazetteer.csv` are in another form and need the mapping named above. The import repeats these checks; if a row breaks a rule, it stops and reports the row instead of dropping it.

### 4.2 `rag`: documents and vectors (proposal for Basmala)

Rows today: 7 documents, 188 passages, 995 windows of 384 numbers. One passage has several windows because the current model reads at most 128 tokens; a passage scores with its best window.

```sql
CREATE SCHEMA rag;

CREATE TABLE rag.index_build (
  build_id        int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  embedding_model text NOT NULL,
  dimensions      int  NOT NULL,                 -- 384 now; 768 for multilingual-e5-base
  query_prefix    text NOT NULL DEFAULT '',      -- e5 models expect 'query: ' and 'passage: '
  passage_prefix  text NOT NULL DEFAULT '',
  bm25_weight real NOT NULL, no_match_score real NOT NULL, min_cosine real NOT NULL,
  built_utc timestamptz NOT NULL, git_commit text,
  is_active boolean NOT NULL DEFAULT false);
CREATE UNIQUE INDEX one_active_build ON rag.index_build (is_active) WHERE is_active;

CREATE TABLE rag.document (
  build_id int REFERENCES rag.index_build ON DELETE CASCADE,
  doc_id text, title text NOT NULL, citation text NOT NULL, url text, sha256 char(64),
  PRIMARY KEY (build_id, doc_id));

CREATE TABLE rag.passage (
  build_id int, chunk_id text, position int NOT NULL, doc_id text NOT NULL,
  page text, page_label text, section text, text text NOT NULL,
  PRIMARY KEY (build_id, chunk_id), UNIQUE (build_id, position),
  FOREIGN KEY (build_id, doc_id) REFERENCES rag.document ON DELETE CASCADE);

CREATE TABLE rag.passage_window (
  build_id int, window_no int, chunk_id text NOT NULL,
  embedding vector NOT NULL,                     -- no fixed size, so both models can be stored side by side
  PRIMARY KEY (build_id, window_no),
  FOREIGN KEY (build_id, chunk_id) REFERENCES rag.passage ON DELETE CASCADE);

-- best window of each passage, the same calculation as today
SELECT chunk_id, max(1 - (embedding <=> %(query_vector)s)) AS cosine
FROM rag.passage_window WHERE build_id = %(build_id)s GROUP BY chunk_id;
```

- **Two index builds can stand side by side.** The comparison of the current model with multilingual-e5-base runs on the same tables, and changing or undoing the choice is one update of `is_active`.
- **No approximate index (HNSW or IVFFlat).** With about 1,000 vectors an exact scan is fast and gives exactly today's ranking. An approximate index could lose passages for no gain.
- **The word search (BM25) stays in Python**, because PostgreSQL's own text ranking uses another formula and would change the results.
- The import checks that every vector has the number of values stated in `dimensions`.

## 5. Example SQL for the demonstration

```sql
-- 1. Distance and join: schools within 800 m of Balata camp, nearest first (expected: 11, as in the MCP tool)
SELECT s.school_id, coalesce(s.name_ar, s.name_en) AS name, round(ST_Distance(s.geom, p.geom)::numeric, 1) AS m
FROM sfr.place p JOIN sfr.school s ON ST_DWithin(s.geom, p.geom, 800)
WHERE p.place_id = 'pcbs:11150960' ORDER BY m;

-- 2. Intersection and aggregation: schools per governorate polygon (expected: Nablus 323)
SELECT g.name_en, count(*) FROM sfr.governorate g JOIN sfr.school s ON ST_Covers(g.geom, s.geom) GROUP BY 1;

-- 3. Buffer and area: share of each locality within 500 m of a school (a map measure, not a risk)
SELECT l.name_ar, round((100 * ST_Area(ST_Intersection(l.geom, b.geom)) / ST_Area(l.geom))::numeric, 1) AS pct
FROM sfr.locality l, (SELECT ST_Union(ST_Buffer(geom, 500, 64)) AS geom FROM sfr.school) b
WHERE l.gov_code = '1115' ORDER BY pct DESC;

-- 4. Statistics beside a spatial count, two separate columns and never divided: the list is of 2015, PCBS of 2024/2025
SELECT g.name_ar, v.value AS pcbs_schools, v.period, count(s.*) AS schools_in_2015_list
FROM sfr.governorate g
JOIN sfr.indicator_value v ON v.geography_code = g.pcbs_code AND v.indicator = 'schools_all_authorities' AND v.period = '2024/2025'
LEFT JOIN sfr.school s ON ST_Covers(g.geom, s.geom) WHERE g.pcode = 'PSE.001.004' GROUP BY 1, 2, 3;

-- 5. Data quality: the MoE locality code disagrees with the polygon that contains the school
SELECT s.school_id, s.moe_locality_name, l.name_ar AS polygon FROM sfr.school s
JOIN sfr.locality l ON ST_Covers(l.geom, s.geom)
JOIN sfr.locality_crosswalk c ON c.loc_code = l.loc_code WHERE c.moe_locid IS DISTINCT FROM s.moe_locality_code;

-- 6. Show that the spatial index works
EXPLAIN ANALYZE SELECT count(*) FROM sfr.place WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint(176508.6, 171829.3), 28191), 2000);
```

PostgreSQL may prefer a sequential scan for query 1 because 323 rows are very few. Query 6 (about 4,000 places) is the honest index demonstration.

## 6. Connection to the system

- `SFR_VECTOR_BACKEND=files|postgis` for the two school tools and `SFR_RAG_BACKEND=files|pgvector` for the document search. Both start as `files`.
- With `postgis`, the two tools select schools with `ST_DWithin(geom, point, r)` (inclusive, like today's `distance <= radius`) and `ST_Covers(area, geom)` (like today's `shapely.covers`). FHI, rain and runoff still come from the rasters.
- `technical` states which source was used.
- Two roles: `sfr_loader` writes during the import; `sfr_reader` can only read, with `default_transaction_read_only = on`. The MCP server uses the reader.
- Settings come from `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`. Each person keeps the password in her own `pgpass.conf`. It never goes into the repository, a log or a chat.

### Coordinate rule

The import writes coordinates that the project has **already** transformed to EPSG:28191, with the same code the tools use. PostgreSQL ships its own PROJ, and another datum path could move points by metres. `ST_Transform` is used only to draw maps. No `ogr2ogr` or `shp2pgsql`, and no change of PATH: this keeps the two GDAL/PROJ installations apart.

## 7. Migration in steps

Each step ends with a check. If the check fails, the setting stays on `files` and nothing else is affected.

| Step | Who | Work | Check before going on |
| --- | --- | --- | --- |
| 0 | Zaina, Basmala | approve this plan; agree on `rag` | decisions in section 10 |
| 1 | Zaina | create the empty database and the two roles in pgAdmin from a prepared script; enter the passwords there | PostGIS answers; the reader cannot write |
| 2 | Integration | `db/schema_sfr.sql`, `scripts/load_postgis.py`: one transaction, refuses an existing schema unless `--rebuild` | row counts and file checksums equal the files; foreign keys and geometries valid |
| 3 | Integration | `mcp_server/vector_store.py` and the two calls in `schools_near` and `schools_in_area` | files and PostGIS give **identical** schools, order and distances (below) |
| 4 | Zaina | open the layers in QGIS, run the example queries | agrees with the earlier QGIS validation |
| 5 | Basmala, or Zaina | obtain pgvector (section 2) | `CREATE EXTENSION vector` works |
| 6 | Basmala | load the **current** index into `rag`, switch inside `src/rag.py` | for her test questions: same passages, same order, scores equal to 4 decimals |
| 7 | Basmala | add the e5-base build, compare, improve the corpus, choose | her retrieval test; new limits for "nothing found" |
| 8 | both | merge on the integration branch, full tests, freeze | all tests pass with both settings |
| 9 | both | acceptance set, then the blind questions | first use of either set |

Steps 1 to 4 do not wait for steps 5 to 7. **Step 6 comes before step 7 on purpose:** moving the storage and changing the model at the same time would hide which one caused a difference.

Check of step 3: all 323 schools as centres at 250, 500, 800, 1,000 and 5,000 m, radii exactly equal to a school's distance, all governorates and localities, and drawn polygons.
Check with the database stopped: answers come from the files with a note, after at most 2 seconds.

## 8. Risks

| Risk | Effect | Answer |
| --- | --- | --- |
| pgvector cannot be built in time | step 6 is late | PostGIS goes ahead alone; the document search keeps its files; option D only if both agree, and named honestly |
| Embedding model and language model together need too much memory | slow answers or a crash in the demonstration | the full ONNX file of multilingual-e5-base is 1.1 GB, the 8-bit version 0.28 GB, against 0.22 GB now; measure with Qwen loaded before choosing |
| multilingual-e5-base is not in the list of the installed `fastembed` 0.9.1 | extra work for Basmala | register it as a custom model, or use `onnxruntime` directly |
| The limits 0.62 and 0.25 were set for the current model | with e5, unrelated questions may seem answered, because its similarity values are generally higher and closer together | set the limits again with her questions inside and outside the topic; never carry them over |
| A changed corpus or model changes the answers of the assistant | today's document results no longer describe the system | repeat the development document questions after the choice, before the freeze |
| Both branches changed `library_tools.py` and `src/rag.py` is Basmala's | merge conflict | one agreed merge; `src/rag.py` is edited by Basmala only |
| Two copies of the data drift apart | old values in answers | checksums are stored and compared at start; one-command rebuild |
| A distance exactly on the radius is rounded differently | one school more or less | tested directly in step 3 |
| An existing database is overwritten | loss of other work | new database name; scripts refuse an existing schema |
| No time left before Sunday | unfinished demonstration | the settings stay on `files`, which is the tested system |

## 9. Time

| Work (integration side) | Working time |
| --- | --- |
| Schema, roles, import with checks | 15 min |
| Switch in the two tools, comparison of both sources | 15 min |
| Tests, setup instructions, two full test runs | 20 min |
| **PostGIS part together** | **about 50 min** |
| `rag` schema and import script, if Basmala wants them prepared by the integration side | 15 min |
| Repeating the 53 development questions after the final choice | about 20 min of computer time |

The people's steps decide the calendar: creating the database, installing the compiler (a large download), the QGIS check, and Basmala's comparison of embedding models. They are not estimated here. To keep Friday and Saturday for acceptance, the PostGIS part should be finished on Thursday 17 December, and Basmala should decide on pgvector and the embedding model by the end of that day or stay with the files.

## 10. Decisions needed

1. Zaina: approve the `sfr` scope (section 4.1, two tools, files as fallback).
2. Zaina: create the new database `school_flood_risk` herself in pgAdmin, from the script prepared in step 1.
3. Zaina: allow `psycopg[binary]` (and `pgvector` for Python) in the project environment.
4. Basmala: agree to the `rag` schema, or change it.
5. Both: which laptop builds pgvector, and whether the compiler may be installed there.

## Sources

[pgvector](https://github.com/pgvector/pgvector) · [conda-forge pgvector files](https://anaconda.org/conda-forge/pgvector/files) · [multilingual-e5-base, ONNX files](https://huggingface.co/intfloat/multilingual-e5-base/tree/main/onnx)
