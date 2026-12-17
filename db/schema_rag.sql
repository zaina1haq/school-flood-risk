-- Schema `rag`: the document index (passages, embedding windows, vectors) in PostgreSQL with pgvector.
-- Design agreed in docs/POSTGIS_DESIGN.md section 4.2 with Basmala's changes of 17 Dec (docs/COORDINATION_BASMALA.md
-- section 4). Built by scripts/load_rag_pgvector.py as the role sfr_loader, inside ONE transaction.
--
-- * The index files in rag/index/ stay the source of truth (scripts/build_rag_index.py); this is a copy.
-- * Several builds can stand side by side (e.g. two embedding models); exactly one is active.
-- * No approximate index (HNSW, IVFFlat): about 1,200 vectors are scanned exactly, so the ranking equals the files.
-- * The word score (BM25) stays in Python: PostgreSQL's text ranking uses another formula.
-- * Needs the extension: CREATE EXTENSION vector;  (once, as postgres; docs/PGVECTOR_PLAN.md)

CREATE SCHEMA rag;
COMMENT ON SCHEMA rag IS 'school-flood-risk: document index, built by scripts/load_rag_pgvector.py';

CREATE TABLE rag.index_build (
  build_id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  embedding_model   text NOT NULL,                     -- e.g. sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
  model_source      text,                              -- the files actually run (Hugging Face repository)
  model_revision    text,                              -- snapshot of that repository; the same name can give other vectors without it
  model_file        text,                              -- the ONNX file
  dimensions        integer NOT NULL CHECK (dimensions > 0),
  max_tokens        integer CHECK (max_tokens > 0),
  query_prefix      text NOT NULL DEFAULT '',          -- '' for MiniLM; 'query: ' for e5 models
  passage_prefix    text NOT NULL DEFAULT '',          -- '' for MiniLM; 'passage: ' for e5 models
  window_words      integer NOT NULL CHECK (window_words > 0),
  window_step       integer NOT NULL CHECK (window_step > 0 AND window_step <= window_words),
  bm25_weight       real NOT NULL CHECK (bm25_weight >= 0),
  no_match_score    real NOT NULL,                     -- below it: "no matching passage"
  min_cosine        real NOT NULL,
  built_utc         timestamptz NOT NULL,              -- when the index files were built
  git_commit        text,
  chunks_sha256     char(64) NOT NULL,                 -- the index files this copy was made from (checked by the search)
  embeddings_sha256 char(64) NOT NULL,
  owner_sha256      char(64) NOT NULL,
  loaded_utc        timestamptz NOT NULL DEFAULT now(),
  is_active         boolean NOT NULL DEFAULT false);
CREATE UNIQUE INDEX index_build_one_active ON rag.index_build (is_active) WHERE is_active;
CREATE UNIQUE INDEX index_build_same_files ON rag.index_build (embeddings_sha256, chunks_sha256);

CREATE TABLE rag.document (
  build_id  integer NOT NULL REFERENCES rag.index_build ON DELETE CASCADE,
  doc_id    text NOT NULL,
  title     text NOT NULL,
  citation  text NOT NULL,
  url       text,
  doc_type  text NOT NULL CHECK (doc_type IN ('pdf', 'markdown')),
  language  text,
  licence   text,
  sha256    char(64) NOT NULL,                         -- of the document file (text files with LF line endings)
  PRIMARY KEY (build_id, doc_id));

CREATE TABLE rag.passage (
  build_id   integer NOT NULL,
  chunk_id   text NOT NULL,
  position   integer NOT NULL CHECK (position >= 0),   -- order in chunks.jsonl
  doc_id     text NOT NULL,
  page       integer CHECK (page > 0),                 -- PDF page; NULL for project documents (cited by section)
  page_label text NOT NULL DEFAULT '',                 -- printed page, e.g. 5-34 in FEMA P-424
  section    text NOT NULL DEFAULT '',
  text       text NOT NULL CHECK (text <> ''),
  PRIMARY KEY (build_id, chunk_id),
  UNIQUE (build_id, position),
  FOREIGN KEY (build_id, doc_id) REFERENCES rag.document ON DELETE CASCADE,
  CHECK (page IS NOT NULL OR section <> ''));         -- every passage can be cited

CREATE TABLE rag.passage_window (
  build_id   integer NOT NULL,
  window_no  integer NOT NULL CHECK (window_no >= 0),  -- order in embeddings.npy
  chunk_id   text NOT NULL,
  input_text text NOT NULL,                            -- exactly what was embedded (prefix, title, section, window)
  embedding  vector NOT NULL,                          -- no fixed size: builds of different models can stand side by side
  PRIMARY KEY (build_id, window_no),
  FOREIGN KEY (build_id, chunk_id) REFERENCES rag.passage ON DELETE CASCADE);
CREATE INDEX passage_window_chunk_idx ON rag.passage_window (build_id, chunk_id);

-- The MCP server reads with this role and can do nothing else ---------------------------------------------------------
GRANT USAGE ON SCHEMA rag TO sfr_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA rag TO sfr_reader;
