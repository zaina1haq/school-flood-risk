-- Schema `sfr`: vector layers, named places, shared indicators and forecast-run metadata of the project.
-- Run by scripts/load_postgis.py inside ONE transaction, as the role sfr_loader. Description: docs/DATABASE.md.
--
-- * The local files stay the source of truth. This schema is a copy that one command rebuilds.
-- * Every geometry is EPSG:28191 and was transformed by the project's own code (pyproj), never by ST_Transform.
-- * Rasters (FHI, S, Ia, rain, runoff) are NOT here: they stay GeoTIFF files.

CREATE SCHEMA sfr;
COMMENT ON SCHEMA sfr IS 'school-flood-risk: built by scripts/load_postgis.py';

-- Where the data come from -------------------------------------------------------------------------------------
CREATE TABLE sfr.data_source (
  source_key  text PRIMARY KEY,
  name        text NOT NULL,
  licence     text,
  source_date text,
  url         text);

CREATE TABLE sfr.import_file (                    -- which file each table was built from (checked when the tools connect)
  file_key    text PRIMARY KEY,
  source_key  text REFERENCES sfr.data_source,
  file_name   text NOT NULL,                      -- path inside the project folder
  sha256      char(64) NOT NULL,
  n_rows      integer NOT NULL CHECK (n_rows >= 0),
  loaded_utc  timestamptz NOT NULL DEFAULT now());

-- Geography ---------------------------------------------------------------------------------------------------
CREATE TABLE sfr.governorate (
  pcode      text PRIMARY KEY,                    -- OCHA COD-AB code
  pcbs_code  text UNIQUE,                         -- NULL for "Latrun No Man's Land", which is not a PCBS governorate
  name_en    text NOT NULL,
  name_ar    text,
  region_en  text NOT NULL,
  source_key text NOT NULL REFERENCES sfr.data_source,
  geom       geometry(MultiPolygon, 28191) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)));

CREATE TABLE sfr.locality (
  loc_code   text PRIMARY KEY CHECK (loc_code ~ '^\d{8}$'),   -- PCBS code: governorate (4 digits) + locality
  gov_code   text NOT NULL REFERENCES sfr.governorate (pcbs_code),
  moe_locid  text,                                -- Ministry code of the same locality, when the Ministry list has it
  name_ar    text NOT NULL,
  name_en    text NOT NULL,
  area_km2   double precision,                    -- as published in the source
  source_key text NOT NULL REFERENCES sfr.data_source,
  geom       geometry(MultiPolygon, 28191) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
  CHECK (left(loc_code, 4) = gov_code));

-- Schools -----------------------------------------------------------------------------------------------------
CREATE TABLE sfr.school (
  school_id          text PRIMARY KEY CHECK (school_id ~ '^NBL-\d{4}$'),
  source_id          text NOT NULL UNIQUE,        -- Ministry of Education code
  name_ar            text,
  name_en            text,
  authority_inferred text,                        -- inferred from the school name (decision A5), not an official field
  directorate        text,
  moe_locality_code  text,
  moe_locality_name  text,
  grid_row           integer NOT NULL CHECK (grid_row >= 0),  -- 100 m cell of the rasters
  grid_col           integer NOT NULL CHECK (grid_col >= 0),
  source_key         text NOT NULL REFERENCES sfr.data_source,
  geom               geometry(Point, 28191) NOT NULL,
  CHECK (name_ar IS NOT NULL OR name_en IS NOT NULL));

CREATE TABLE sfr.school_locality (                -- verified PCBS locality of each school (docs/STAGE5_VALIDATION_2026-12-16.md)
  school_id text PRIMARY KEY REFERENCES sfr.school ON DELETE CASCADE,
  loc_code  text NOT NULL REFERENCES sfr.locality,
  method    text NOT NULL);

-- Named places ------------------------------------------------------------------------------------------------
CREATE TABLE sfr.place (
  place_id        text PRIMARY KEY,
  kind            text NOT NULL CHECK (kind IN ('governorate','locality','populated_place','school','refugee_camp','university','landmark')),
  name_ar         text,
  name_en         text,
  aliases         jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(aliases) = 'array'),
  gov_pcode       text REFERENCES sfr.governorate,
  loc_code        text REFERENCES sfr.locality,
  school_id       text REFERENCES sfr.school,     -- only the 323 schools of the screening layer
  location_method text,
  source_key      text NOT NULL REFERENCES sfr.data_source,
  source_id       text,
  geom            geometry(Point, 28191));        -- a named point, never a boundary; NULL = no verified location

-- Shared indicators (PCBS). Filled with --pcbs (Basmala agreed on 17 Dec, with indicator_level and the two checks).
CREATE TABLE sfr.indicator (
  indicator text PRIMARY KEY,
  label_ar  text NOT NULL,
  label_en  text NOT NULL,
  unit      text NOT NULL);

CREATE TABLE sfr.indicator_level (               -- the levels at which PCBS publishes each indicator (Basmala, 17 Dec):
  indicator       text NOT NULL REFERENCES sfr.indicator,   -- a value at any other level is refused by the database
  geography_level text NOT NULL CHECK (geography_level IN ('country','region','governorate','locality')),
  PRIMARY KEY (indicator, geography_level));

CREATE TABLE sfr.indicator_value (
  indicator       text NOT NULL REFERENCES sfr.indicator,
  geography_level text NOT NULL CHECK (geography_level IN ('country','region','governorate','locality')),
  geography_code  text NOT NULL,                  -- no foreign key: four levels; the import checks every code
  period          text NOT NULL,
  value           double precision,               -- NULL = not available in the PCBS table, never 0
  data_type       text NOT NULL CHECK (data_type IN ('administrative','census','projection')),
  source_title    text NOT NULL,
  source_url      text NOT NULL,
  accessed        date NOT NULL,
  note            text,
  PRIMARY KEY (indicator, geography_code, period),
  FOREIGN KEY (indicator, geography_level) REFERENCES sfr.indicator_level,   -- only the levels PCBS publishes
  CHECK (period ~ '^\d{4}(/\d{4})?$'),             -- calendar year 2017 or scholastic year 2024/2025
  CHECK (value IS NULL OR value >= 0));

-- Forecast runs: metadata only. The tools never choose a forecast from this table (src/refresh.py and the files do).
CREATE TABLE sfr.forecast_run (
  run_id           text PRIMARY KEY,
  forecast_day     date NOT NULL,                 -- local day, Asia/Hebron
  model_run_utc    timestamptz NOT NULL,
  window_start_utc timestamptz NOT NULL,
  window_end_utc   timestamptz NOT NULL,
  published_utc    timestamptz,                   -- NULL for runs made before the completion manifest existed
  bundle_schema    text NOT NULL,
  rain_file        text NOT NULL,
  runoff_file      text NOT NULL,
  source_key       text NOT NULL REFERENCES sfr.data_source,
  CHECK (window_end_utc > window_start_utc AND window_start_utc >= model_run_utc));

-- Indexes -----------------------------------------------------------------------------------------------------
CREATE INDEX governorate_geom_gist ON sfr.governorate USING gist (geom);
CREATE INDEX locality_geom_gist    ON sfr.locality    USING gist (geom);
CREATE INDEX school_geom_gist      ON sfr.school      USING gist (geom);
CREATE INDEX place_geom_gist       ON sfr.place       USING gist (geom);
CREATE INDEX locality_gov_idx      ON sfr.locality (gov_code);
CREATE INDEX school_locality_idx   ON sfr.school_locality (loc_code);
CREATE INDEX place_kind_idx        ON sfr.place (kind, gov_pcode);
CREATE INDEX indicator_geo_idx     ON sfr.indicator_value (geography_code, indicator);
CREATE INDEX forecast_day_idx      ON sfr.forecast_run (forecast_day, model_run_utc DESC);

-- The MCP server reads with this role and can do nothing else --------------------------------------------------
GRANT USAGE ON SCHEMA sfr TO sfr_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA sfr TO sfr_reader;
