# The PostGIS database

**Written for:** Zaina and Basmala (setup and use) and the discussion (what it does and why).
**Status, 18 December 2026:** created, filled and verified on Zaina's computer (sections 8 and 9). Since 18 Dec the PCBS tables are filled too (`indicator_level`, 8,221 values; every value and NULL compared with the source file). The tools use the files unless PostGIS is switched on (section 5). Basmala's computer is not set up yet. pgvector: the code and schema `rag` are merged, but the extension is not installed (`docs/PGVECTOR_INSTALL_PROCEDURE.md`).
**Related:** `docs/POSTGIS_DESIGN.md` (the plan and the options considered), `docs/PGVECTOR_PLAN.md` (document vectors).

## 1. What it is

One local database, `school_flood_risk`, holds the vector layers, the named places and the metadata of the forecast runs. Three MCP tools select schools with PostGIS when this is switched on.

```mermaid
flowchart LR
  F[Local files: source of truth] -->|scripts/load_postgis.py, role sfr_loader| D[(PostGIS: schema sfr)]
  D -->|role sfr_reader, read-only| V[mcp_server/vector_store.py]
  F -->|fallback, always named| V
  R[GeoTIFF: FHI, S, rain, runoff] --> T[MCP tools]
  V -->|which schools, distances| T
  T --> A[Assistant and map]
```

- **The files stay the source of truth.** The database is a copy that one command rebuilds.
- **Rasters stay GeoTIFF.** FHI, S, rain and runoff are whole-grid calculations already validated in QGIS.
- **Nothing scientific moved into SQL.** FHI, forecast rain, calculated runoff and real flooding stay separate things; no table combines them into a score.

## 2. Entity-relationship diagram

```mermaid
erDiagram
  data_source ||--o{ governorate : "comes from"
  data_source ||--o{ locality : "comes from"
  data_source ||--o{ school : "comes from"
  data_source ||--o{ place : "comes from"
  data_source ||--o{ forecast_run : "comes from"
  data_source |o--o{ import_file : "read from"
  governorate ||--o{ locality : contains
  governorate |o--o{ place : contains
  school ||--|| school_locality : "verified in"
  locality ||--o{ school_locality : ""
  locality |o--o{ place : "PCBS code"
  school |o--o{ place : "kind = school"
  indicator ||--o{ indicator_level : "published at"
  indicator_level ||--o{ indicator_value : "only these levels"
  indicator ||--o{ indicator_value : has

  governorate { text pcode PK
                text pcbs_code UK
                geometry geom "MultiPolygon 28191" }
  locality { text loc_code PK
             text gov_code FK
             geometry geom "MultiPolygon 28191" }
  school { text school_id PK
           text source_id UK
           int grid_row
           int grid_col
           geometry geom "Point 28191" }
  school_locality { text school_id PK,FK
                    text loc_code FK
                    text method }
  place { text place_id PK
          text kind
          text gov_pcode FK
          text loc_code FK
          text school_id FK
          geometry geom "Point 28191 or NULL" }
  forecast_run { text run_id PK
                 date forecast_day
                 text runoff_file }
  indicator { text indicator PK }
  indicator_level { text indicator PK,FK
                    text geography_level PK }
  indicator_value { text indicator PK,FK
                    text geography_level FK
                    text geography_code PK
                    text period PK
                    float value "NULL = not available" }
```

### Document tables (schema `rag`)

```mermaid
erDiagram
  index_build ||--o{ document : contains
  document ||--o{ passage : "is cut into"
  passage ||--o{ passage_window : "has vectors"
  index_build { int build_id PK
                text embedding_model
                text model_revision
                int dimensions "384"
                text embeddings_sha256 "checked by the search"
                bool is_active "exactly one" }
  document { int build_id PK,FK
             text doc_id PK
             text citation
             text sha256 }
  passage { int build_id PK,FK
            text chunk_id PK
            text doc_id FK
            int page "or a section"
            text text }
  passage_window { int build_id PK,FK
                   int window_no PK
                   text chunk_id FK
                   text input_text
                   vector embedding }
```

On 18 December: 1 active build, 10 documents, 253 passages, 1,223 windows. Full definition: `db/schema_rag.sql`. The two schemas are independent: no table of `sfr` refers to `rag`.

## 3. Tables

Full definitions with all rules: `db/schema_sfr.sql`.

| Table | Rows | Content | File |
| --- | --- | --- | --- |
| `data_source` | 6 | publisher, licence, date, link | `SOURCES` in `mcp_server/responses.py` |
| `import_file` | 7 | file, SHA-256, rows, import time | the files below |
| `governorate` | 17 | COD-AB boundaries: 16 governorates and Latrun No Man's Land (no PCBS code, kept as in the source) | `pse_admin2.shp` |
| `locality` | 613 | PCBS locality boundaries | `localities_pcbs.gpkg` |
| `school` | 323 | schools of Nablus Governorate (Ministry / UNICEF 2015) and their raster cell | `schools_primary_moe2015.gpkg` |
| `school_locality` | 323 | the verified PCBS locality of each school and how it was verified | `school_locality_nablus.csv` |
| `place` | 4,079 | names for the search; 6 localities have no verified location (NULL) | `gazetteer.csv` |
| `forecast_run` | one per published run | day, model run, time window, raster file names | metadata of the bundles |
| `indicator`, `indicator_level`, `indicator_value` | 8, 16 and 8,221 with `--pcbs` (empty without) | PCBS values exactly as published, only at the levels PCBS publishes them | `pcbs_indicators.csv` |

- **The PCBS tables are filled with `--pcbs`** (Basmala agreed on 17 Dec and added `indicator_level`: the database refuses a value at a level PCBS does not publish, a period that is not `2017` or `2024/2025` in form, and a negative value). `--check` compares every one of the 8,221 values with the file.
- **The PCBS tool reads these tables when `SFR_PCBS_BACKEND=postgres`** (18 December, `mcp_server/pcbs_store.py`). The default is the CSV file. Values, units, periods, sources and notes come from PostgreSQL; names of places come from the crosswalk file, which also finds the place.
- **`forecast_run` is information only.** Since 18 December `scripts/refresh_forecast.py` renews it after every refresh (`docs/FORECAST_REFRESH.md`, section 1.1). The tools choose tomorrow's forecast from the validated bundles, never from this table.
- **Rules inside the database:** 13 references between tables, unique keys, valid and non-empty polygons, correct coordinate system, locality code inside its governorate, forecast window after the model run.

## 4. Spatial SQL and indexes

| Question | SQL | Rule |
| --- | --- | --- |
| Schools within a distance | `ST_DWithin(school.geom, point, r)`, order and value from `ST_Distance` | distance ≤ radius, straight line, EPSG:28191; a school exactly on the circle counts |
| Schools in a governorate | `JOIN governorate ON ST_Covers(governorate.geom, school.geom)` | inside or on the boundary |
| Schools in a drawn polygon | `ST_Covers(polygon, school.geom)` | inside or on the boundary |

- **Why `ST_Covers` and not `ST_Contains`:** `ST_Contains` leaves out points exactly on the edge, and the approved rule includes them. For points, `ST_Covers` and `ST_Intersects` give the same answer.
- **A circle uses the exact distance, not a buffer polygon.** A buffer is a polygon with straight sides, slightly inside the true circle. This is the effect found in QGIS on 13 December (73 cells instead of 81, `docs/QGIS_VALIDATION.md`).
- **GiST indexes** on the geometry of `governorate`, `locality`, `school` and `place`. With only 323 schools PostgreSQL may rightly read the whole table; the 4,079 places show the index at work (demo query 9).
- **Coordinates are transformed once, by the project's own code,** and copied bit for bit. PostgreSQL has its own PROJ, and another transformation path could move points by metres. `ST_Transform` is used only to draw maps.

### Which tools use it

| Tool | PostGIS | Reason |
| --- | --- | --- |
| `schools_near`, `schools_in_area`, `aggregate` with an area | yes | they select points by distance or polygon |
| `resolve_study_area`, `area_by_class`, `runoff_scenario`, `point_query` | no | they count raster cells |
| `search_places` | no | spelling variants and similarity are text rules in Python; no spatial question |
| `pcbs_indicator` | PostgreSQL tables, own switch | values by code and period; no spatial question |
| `search_documents` | pgvector, own switch | cosine of the question with the 1,223 stored vectors (schema `rag`) |
| `school_profile`, `list_layers`, `describe_layer` | no | lookup by code |

## 5. Setup on a new computer

Needs PostgreSQL 17 with PostGIS, the project data (`docs/SETUP_GUIDE.md` section 2) and `pip install -r requirements.txt`. Each laptop has its own copy; nothing is shared over a network.

1. **Create the database and the two roles.** Run it yourself in a terminal; it asks for the password of the PostgreSQL user `postgres`:
   ```
   .venv\Scripts\python scripts\create_database.py
   ```
   It creates random passwords for `sfr_loader` and `sfr_reader` and stores them only in your own `%APPDATA%\postgresql\pgpass.conf`. It refuses to touch a database of the same name that it did not create.
2. **Copy the data and check the copy:**
   ```
   .venv\Scripts\python scripts\load_postgis.py
   ```
3. **Switch the tools to PostGIS**, in the terminal that starts the assistant:
   ```
   $env:SFR_VECTOR_BACKEND = "postgis"
   $env:SFR_PCBS_BACKEND = "postgres"      # PCBS values, needs load_postgis.py --pcbs
   $env:SFR_RAG_BACKEND = "pgvector"       # documents, needs load_rag_pgvector.py
   ```

| When | Command |
| --- | --- |
| A data file changed | `load_postgis.py --rebuild` |
| The list of runs, if the automatic step was off or failed | `load_postgis.py --forecast-runs` |
| Compare database and files at any time | `load_postgis.py --check` |

**Seeing it in pgAdmin:** server `localhost`, database `school_flood_risk`, Schemas, `sfr`, Tables.

**Documents in pgvector (schema `rag`, by Basmala):** install as in `docs/PGVECTOR_INSTALL_PROCEDURE.md` section 0, then `scripts/load_rag_pgvector.py`, and `--check` at any time. After a new document index: `--rebuild`. Details: `docs/PGVECTOR_PLAN.md` §5.

## 6. Connection to the MCP server

- All 13 tools keep their names, descriptions, inputs and results. `technical.school_selection` is new: what was requested, what was used, the spatial predicate, and the reason of a fallback.
- **The fallback is never silent.** If PostGIS cannot be used, the files give the same schools, `used` says `files`, `fallback_reason` gives the cause, and the answer carries the warning `postgis_unavailable_files_used`. With `SFR_VECTOR_FALLBACK=none` the tool returns `data_unavailable` instead.
- Causes: `no_connection`, `schema_missing`, `role_is_not_read_only`, `database_copy_is_out_of_date`, `query_failed`, `driver_not_installed`.
- **An old copy is refused.** The checksums stored at the import are compared with the files on this computer.
- After a failure the database is tried again after 30 seconds.
- **PCBS values** follow the same rules with `SFR_PCBS_BACKEND` (`files`, `postgres`) and `SFR_PCBS_FALLBACK` (`files`, `none`). `technical.statistics_store` (in an error: `details.statistics_store`) names what was requested and used. One more cause: `pcbs_tables_are_empty`.
- **Same numbers, 18 December:** all 8,221 rows and every column are equal to the CSV, the 56 empty values stay empty, and 12 complete answers are identical with both stores, errors included. One label differs: "Jerusalem J1" has no crosswalk row, so the tool cannot find it by name in either store. Tests: `tests/test_pcbs_store.py`.

## 7. Security

- `sfr_reader` has only SELECT, starts every session read-only and has a 5-second limit per query. The server refuses a role that could write.
- The language model never writes SQL. The three queries are fixed and their values are bound parameters.
- No password is in the project, a log, an answer or the settings passed to the server. `.env` files are ignored by Git, and a test checks that no password file is in the project.

## 8. Verification (16 December 2026, on Zaina's computer)

| Check | How | Result |
| --- | --- | --- |
| Files consistent before the import | keys and references of all tables | no problem |
| Copy equals the files | `load_postgis.py --check`, 24 checks | all passed: every coordinate of 17 governorates, 613 localities, 323 schools and 4,056 places, bit for bit; all attributes of the first three and of `school_locality`; no invalid polygon; only EPSG:28191; 4 spatial indexes |
| Same schools and distances as the files | 323 centres × 5 distances; 323 radii exactly equal to a distance; 17 governorates; 67 Nablus localities; 100 random triangles with schools on their corners | no difference |
| Whole tool answers | 5 in-process calls, and 4 calls through the real MCP server | identical |
| Rights of the reader | 7 kinds of write attempt, each with the read-only setting on and off | all refused |
| Failures | server not reachable, database missing, role that can write (real); cut connection, old copy, missing schema (simulated) | the files answer with the reason, or `data_unavailable` when the fallback is off |
| Demonstration queries | all 12, as the reader | work |
| **Full test suite** | once with files, once with PostGIS and **no fallback allowed** | **917 passed, 0 skipped, both times** |
| Assistant with Qwen | one question: schools within 800 m of Balata camp | 11 schools, PostGIS named in the technical details |

The service itself was not stopped for a test; an unreachable port was used instead. Speed is the same with both stores (about 10 ms for `schools_near`).

## 9. Comparison with QGIS

`scripts/qgis_reference.py` lets QGIS 4.2.3 calculate the references itself, from the original files, with its own GDAL, PROJ and GEOS. It imports nothing from the project and does not know the database. `scripts/compare_postgis_qgis.py` compares the results.

| Compared | QGIS method | Result |
| --- | --- | --- |
| School identities and coordinates | layer read by QGIS | 323 of 323 identical; also identical to the layer Zaina saved on 13 December |
| Distances between all pairs of schools | planar distance | 104,329 distances, no difference |
| Schools within 250, 500, 800, 1,000 and 5,000 m of each school | QGIS distances | 1,615 circles, no difference |
| Schools within 500, 1,000 and 3,000 m of five schools | tool "Extract within distance" | 15 selections, no difference |
| Schools per governorate and per locality | "Join attributes by location", intersect | Nablus 323; 60 localities, 323 schools; no difference with `ST_Covers` and with `ST_Intersects` |
| Areas of 17 governorates (reprojected by QGIS) and 613 localities | area of the geometry | largest relative difference 7 in 10^13 |
| Cell centres within 250 and 500 m of NBL-1145 | exact distance, 13 December | 21 and 81, the same |
| The same centres in the buffer **polygon** of QGIS | 13 December: 69 and 73 | the same: 69 without the edge (`ST_Contains`), 73 with it (`ST_Covers`) |

The last row confirms the explanation given on 13 December: exactly four centres lie on corners of the buffer polygon. It also shows why the tools use the exact distance (81) and not a buffer polygon.

PostGIS and QGIS both use the GEOS library for polygon tests, in different versions. The comparison therefore checks the data, the coordinate systems and the rules more than the polygon algorithm itself.

To repeat it:

```
<OSGeo4W>\bin\python-qgis.bat scripts\qgis_reference.py <output.json>
.venv\Scripts\python scripts\compare_postgis_qgis.py <output.json>
```

## 10. Limits and risks

- The school list is of 2015 and covers Nablus Governorate only. The database does not change that.
- A school is one point, not a building.
- With 323 schools PostGIS is not faster than the files. Its value here is a checked relational model, standard spatial SQL and a base for more data.
- "Jerusalem J1" (PCBS code 12410000) has population values but no locality polygon in the PCBS layer. It stays in the values and has no row in `locality`.
- The copy can be older than the files; the checksum check finds this for schools and governorates, `--check` finds it for every table.

## 11. Showing it to the professor

1. In pgAdmin, open the `sfr` schema and the ERD (right-click the database, "ERD For Database").
2. Open `db/demo_queries.sql` in the Query Tool and run queries 1, 2, 3 and 5. Query 5 shows the map: click the map button on the `geom` column.
3. Run query 9 to show the spatial index, and query 12 to show that the server can only read.
4. Ask the assistant for the schools within 800 m of Balata camp. The technical details name PostGIS, and the 11 schools are those of query 2.

## 12. Implementation log

| Date | Step | Result |
| --- | --- | --- |
| 16 Dec | Checkpoint `8509dad` verified; H9 issues fixed | `docs/AGENT_ARCHITECTURE.md` section 5.1 |
| 16 Dec | Driver `psycopg[binary]` 3.3.10 installed in the project environment | no conflicts (`pip check`) |
| 16 Dec | Schema, setup script, import, store switch, demo queries | files in `db/`, `scripts/`, `src/postgis_load.py`, `mcp_server/vector_store.py` |
| 16 Dec | Files checked for the import | no broken key or reference; PCBS code 12410000 found without polygon and documented |
| 16 Dec | Change against the plan: `import_file` separated from `data_source`; the locality crosswalk became the column `locality.moe_locid` | fewer repeated values |
| 16 Dec | Zaina created the database; import, live tests, QGIS comparison | sections 8 and 9. One expected value in the first comparison was wrong (69 instead of 69 and 73 for the buffer polygon) and was corrected after finding the four points on its corners; demo query 6 found no place by name and now uses the place ID |
| 16 Dec | One rounding rule for circles (one billionth of a metre) now applies to `schools_near` too; before, only `schools_in_area` had it | existing tests unchanged and passing |
