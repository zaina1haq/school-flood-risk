"""The document index in PostgreSQL with pgvector (schema `rag`, db/schema_rag.sql; Zaina's plan of 16 Dec, item 5).

The index files in rag/index/ stay the source of truth. `load()` copies one build of them into the database, checks the
copy (every vector bit for bit), and makes it the active build. `STORE.cosines()` lets the search take the cosines from
pgvector instead of NumPy; the passages, the word score (BM25) and the limits stay those of src/rag.py, so the answer
is the same as with the files (tests/test_rag_pgvector.py). The search uses the database only when it is asked to:

  SFR_RAG_BACKEND   "files" (default) or "pgvector"
  SFR_RAG_FALLBACK  "files" (default): if pgvector cannot be used, the files answer AND the answer says so
                    (index.store.fallback_reason, MCP warning pgvector_unavailable_files_used); "none": an error instead
  PGHOST, PGPORT, PGDATABASE, PGUSER   as for the PostGIS store (default localhost, 5432, school_flood_risk, sfr_reader)

The password is never a setting of the project: libpq reads it from the user's own pgpass file.
Safety, as in mcp_server/vector_store.py: one fixed query with bound parameters, a read-only session with time limits,
a role that could write is refused, and the checksums of the index files stored at the load must equal the files on
this computer, so an old copy is never used.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path

import numpy as np

from src import config, rag

log = logging.getLogger("src.rag_store")
SCHEMA_SQL = config.ROOT / "db" / "schema_rag.sql"
BACKENDS = ("files", "pgvector")
FALLBACK_WARNING = "pgvector_unavailable_files_used"
RETRY_S = 30.0
MODEL_SOURCE = "Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q"     # the ONNX files fastembed runs for rag.MODEL
MODEL_FILE, MAX_TOKENS = "model_optimized.onnx", 128
SQL_COSINES = ("SELECT p.position, max(1 - (w.embedding <=> %(q)s::vector)) FROM rag.passage_window w "
               "JOIN rag.passage p ON p.build_id = w.build_id AND p.chunk_id = w.chunk_id "
               "WHERE w.build_id = %(b)s GROUP BY p.position ORDER BY p.position")
SQL_READY = ("SELECT b.build_id, b.embedding_model, b.dimensions, b.chunks_sha256, b.embeddings_sha256, "
             "(SELECT count(*) FROM rag.passage p WHERE p.build_id = b.build_id), "
             "has_table_privilege('rag.passage_window', 'INSERT, UPDATE, DELETE, TRUNCATE') "
             "FROM rag.index_build b WHERE b.is_active")


class StoreUnavailable(Exception):
    """pgvector cannot be used now; `reason` is a fixed code without private details."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


_SHA_CACHE: dict = {}


def index_fingerprint(folder: Path = rag.INDEX_DIR) -> dict:
    """SHA-256 of the three index files (cached by size and time, so a search does not re-read them)."""
    out = {}
    for key, name in (("chunks", "chunks.jsonl"), ("embeddings", "embeddings.npy"), ("owner", "window_owner.npy")):
        p = folder / name
        st = p.stat()
        sig = (str(p), st.st_size, st.st_mtime_ns)
        if sig not in _SHA_CACHE:
            _SHA_CACHE[sig] = sha256(p)
        out[key] = _SHA_CACHE[sig]
    return out


def vector_text(v: np.ndarray) -> str:
    """pgvector text form; 9 significant digits give every float32 back exactly."""
    return "[" + ",".join(format(float(x), ".9g") for x in v) + "]"


def model_revision() -> str | None:
    try:
        from src.model_cache import resolve_cache_dir
        ref = resolve_cache_dir()[0] / f"models--{MODEL_SOURCE.replace('/', '--')}" / "refs" / "main"
        return ref.read_text(encoding="utf-8").strip() or None
    except (OSError, ImportError):
        return None


# ---------------------------------------------------------------------------------------------- what is copied

def build_rows(folder: Path = rag.INDEX_DIR, manifest_path: Path = rag.CORPUS_DIR / "manifest.json") -> dict:
    """Rows of one build, read from the index files, with the windows' text rebuilt exactly as build_rag_index.py does."""
    meta = json.loads((folder / "index_meta.json").read_text(encoding="utf-8"))
    chunks = [json.loads(x) for x in (folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    vecs = np.load(folder / "embeddings.npy")
    owner = np.load(folder / "window_owner.npy")
    if meta.get("model") != rag.MODEL or vecs.shape != (len(owner), meta.get("dimensions")):
        raise ValueError("index_meta.json does not describe these index files (model or size); rebuild the index")
    texts, own = [], []
    for i, c in enumerate(chunks):
        head = c["title"] + ". " + (c["section"] + ". " if c["section"] else "")
        for w in rag.windows(c["text"]):
            texts.append(head + w)
            own.append(i)
    if own != owner.tolist():
        raise ValueError("the window texts rebuilt from chunks.jsonl do not match window_owner.npy")
    man = {d["id"]: d for d in json.loads(Path(manifest_path).read_text(encoding="utf-8"))["documents"]}
    used = list(dict.fromkeys(c["doc_id"] for c in chunks))
    corpus = meta.get("corpus") or {}
    missing = [d for d in used if d not in man or d not in corpus]
    if missing:
        raise ValueError(f"documents of the index that are not in the manifest or index_meta.json: {missing}")
    fp = index_fingerprint(folder)
    build = {"embedding_model": rag.MODEL, "model_source": MODEL_SOURCE, "model_revision": model_revision(),
             "model_file": MODEL_FILE, "dimensions": int(vecs.shape[1]), "max_tokens": MAX_TOKENS,
             "query_prefix": "", "passage_prefix": "", "window_words": rag.WINDOW_WORDS, "window_step": rag.WINDOW_STEP,
             "bm25_weight": rag.BM25_WEIGHT, "no_match_score": rag.NO_MATCH_SCORE, "min_cosine": rag.MIN_COSINE,
             "built_utc": meta["built_utc"], "git_commit": meta.get("git_commit") or None,
             "chunks_sha256": fp["chunks"], "embeddings_sha256": fp["embeddings"], "owner_sha256": fp["owner"]}
    docs = [{"doc_id": d, "title": man[d]["title"], "citation": man[d]["citation"], "url": man[d].get("url"),
             "doc_type": man[d]["type"], "language": man[d].get("language"), "licence": man[d].get("licence"),
             "sha256": corpus[d]["sha256"]} for d in used]
    passages = [{"chunk_id": c["chunk_id"], "position": i, "doc_id": c["doc_id"], "page": c["page"],
                 "page_label": c["page_label"] or "", "section": c["section"] or "", "text": c["text"]}
                for i, c in enumerate(chunks)]
    windows = [{"window_no": n, "chunk_id": chunks[own[n]]["chunk_id"], "input_text": texts[n]} for n in range(len(texts))]
    return {"build": build, "documents": docs, "passages": passages, "windows": windows, "vectors": vecs}


# ---------------------------------------------------------------------------------------------- loading (sfr_loader)

def connect(user: str = "sfr_loader", **kw):
    import psycopg
    env = os.environ.get
    return psycopg.connect(host=env("PGHOST", "localhost"), port=env("PGPORT", "5432"), dbname=env("PGDATABASE", "school_flood_risk"),
                           user=user, connect_timeout=5, application_name="sfr_rag_loader", **kw)


def load(conn, folder: Path = rag.INDEX_DIR, rebuild: bool = False, activate: bool = True) -> dict:
    """Copy the index files into schema `rag` in ONE transaction and check the copy; returns the build and the checks.
    rebuild=True drops schema `rag` first (every stored build). The same files are never stored twice."""
    rows = build_rows(folder)
    b = rows["build"]
    with conn.transaction():
        if not conn.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'").fetchone():
            raise RuntimeError("pgvector is not installed in this database: run `CREATE EXTENSION vector;` once as the "
                               "user postgres (pgAdmin, Query Tool), see docs/PGVECTOR_PLAN.md")
        if rebuild:
            conn.execute("DROP SCHEMA IF EXISTS rag CASCADE")
        if not conn.execute("SELECT 1 FROM pg_namespace WHERE nspname = 'rag'").fetchone():
            conn.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
        same = conn.execute("SELECT build_id FROM rag.index_build WHERE embeddings_sha256 = %s AND chunks_sha256 = %s",
                            (b["embeddings_sha256"], b["chunks_sha256"])).fetchone()
        if same:
            raise RuntimeError(f"these index files are already stored as build {same[0]}; use --rebuild to replace all builds")
        cols = list(b)
        build_id = conn.execute(f"INSERT INTO rag.index_build ({', '.join(cols)}) VALUES ({', '.join('%s' for _ in cols)}) "
                                "RETURNING build_id", [b[c] for c in cols]).fetchone()[0]
        with conn.cursor() as cur:
            with cur.copy("COPY rag.document (build_id, doc_id, title, citation, url, doc_type, language, licence, sha256) "
                          "FROM STDIN") as cp:
                for d in rows["documents"]:
                    cp.write_row([build_id, d["doc_id"], d["title"], d["citation"], d["url"], d["doc_type"], d["language"],
                                  d["licence"], d["sha256"]])
            with cur.copy("COPY rag.passage (build_id, chunk_id, position, doc_id, page, page_label, section, text) FROM STDIN") as cp:
                for p in rows["passages"]:
                    cp.write_row([build_id, p["chunk_id"], p["position"], p["doc_id"], p["page"], p["page_label"],
                                  p["section"], p["text"]])
            with cur.copy("COPY rag.passage_window (build_id, window_no, chunk_id, input_text, embedding) FROM STDIN") as cp:
                for w, v in zip(rows["windows"], rows["vectors"]):
                    cp.write_row([build_id, w["window_no"], w["chunk_id"], w["input_text"], vector_text(v)])
        checks = check(conn, build_id, rows)
        bad = [c for c in checks if not c["ok"]]
        if bad:
            raise RuntimeError("the copy differs from the index files, so it was cancelled: " + json.dumps(bad)[:1500])
        if activate:
            conn.execute("UPDATE rag.index_build SET is_active = false WHERE is_active")
            conn.execute("UPDATE rag.index_build SET is_active = true WHERE build_id = %s", (build_id,))
    return {"build_id": build_id, "checks": checks}


def check(conn, build_id: int, rows: dict | None = None) -> list[dict]:
    """Compare a stored build with the index files: counts, texts, and every vector bit for bit (as float32)."""
    rows = rows or build_rows()
    out = []

    def add(name, got, want):
        out.append({"check": name, "ok": bool(got == want), "database": got if np.isscalar(got) else None,
                    "files": want if np.isscalar(want) else None})

    one = lambda sql: conn.execute(sql, (build_id,)).fetchone()[0]  # noqa: E731
    add("documents", one("SELECT count(*) FROM rag.document WHERE build_id = %s"), len(rows["documents"]))
    add("passages", one("SELECT count(*) FROM rag.passage WHERE build_id = %s"), len(rows["passages"]))
    add("windows", one("SELECT count(*) FROM rag.passage_window WHERE build_id = %s"), len(rows["windows"]))
    add("vectors of another size than the build", conn.execute(
        "SELECT count(*) FROM rag.passage_window w JOIN rag.index_build b USING (build_id) "
        "WHERE w.build_id = %s AND vector_dims(w.embedding) <> b.dimensions", (build_id,)).fetchone()[0], 0)
    db_p = conn.execute("SELECT chunk_id, doc_id, page, page_label, section, text FROM rag.passage WHERE build_id = %s "
                        "ORDER BY position", (build_id,)).fetchall()
    add("passage texts and citations", [tuple(x) for x in db_p],
        [(p["chunk_id"], p["doc_id"], p["page"], p["page_label"], p["section"], p["text"]) for p in rows["passages"]])
    db_w = conn.execute("SELECT chunk_id, input_text, embedding::text FROM rag.passage_window WHERE build_id = %s "
                        "ORDER BY window_no", (build_id,)).fetchall()
    add("window texts", [(c, t) for c, t, _ in db_w], [(w["chunk_id"], w["input_text"]) for w in rows["windows"]])
    vec = np.array([json.loads(e) for _, _, e in db_w], dtype="float32")
    add("vectors identical (float32, bit for bit)", vec.shape == rows["vectors"].shape and bool(np.array_equal(vec, rows["vectors"])), True)
    norms = np.linalg.norm(vec, axis=1) if len(vec) else np.array([1.0])
    add("vectors of length 1 (± 1e-4)", bool(np.all(np.abs(norms - 1) < 1e-4)), True)
    return out


# ---------------------------------------------------------------------------------------------- search (sfr_reader)

class _Store:
    def __init__(self):
        self.lock, self.conn, self.failed_until, self.reason, self.build = threading.Lock(), None, 0.0, "", None

    def _connect(self):
        try:
            import psycopg
        except ImportError:
            raise StoreUnavailable("driver_not_installed") from None
        env = os.environ.get
        try:
            conn = psycopg.connect(host=env("PGHOST", "localhost"), port=env("PGPORT", "5432"), dbname=env("PGDATABASE", "school_flood_risk"),
                                   user=env("PGUSER", "sfr_reader"), connect_timeout=2, autocommit=True, application_name="sfr_rag_search",
                                   options="-c default_transaction_read_only=on -c statement_timeout=5000")
        except psycopg.OperationalError as exc:
            log.warning("pgvector connection failed: %s", type(exc).__name__)
            raise StoreUnavailable("no_connection") from None
        try:
            row = conn.execute(SQL_READY).fetchone()
            if row is None:
                raise StoreUnavailable("no_active_build")
            build_id, model, dims, chunks_sha, emb_sha, n, can_write = row
            if can_write:
                raise StoreUnavailable("role_is_not_read_only")
            fp = index_fingerprint()
            if model != rag.MODEL or chunks_sha != fp["chunks"] or emb_sha != fp["embeddings"]:
                raise StoreUnavailable("database_copy_is_out_of_date")
        except StoreUnavailable:
            conn.close()
            raise
        except psycopg.Error as exc:
            conn.close()
            log.warning("pgvector is not ready: %s", type(exc).__name__)
            raise StoreUnavailable("schema_missing") from None
        self.build = {"build_id": build_id, "dimensions": dims, "passages": n}
        return conn

    def cosines(self, q: np.ndarray, n_passages: int) -> tuple[np.ndarray, int]:
        """Best-window cosine of every passage, in passage order, computed by pgvector; and the build used."""
        with self.lock:
            if time.monotonic() < self.failed_until:
                raise StoreUnavailable(self.reason)
            for attempt in (1, 2):
                fresh = self.conn is None
                try:
                    if fresh:
                        self.conn = self._connect()
                    if self.build["passages"] != n_passages:
                        raise StoreUnavailable("database_copy_is_out_of_date")
                    rows = self.conn.execute(SQL_COSINES, {"q": vector_text(q), "b": self.build["build_id"]}).fetchall()
                    if [r[0] for r in rows] != list(range(n_passages)):
                        raise StoreUnavailable("database_copy_is_out_of_date")
                    return np.array([r[1] for r in rows], dtype="float64"), self.build["build_id"]
                except StoreUnavailable as exc:
                    self._fail(exc.reason)
                    raise
                except Exception as exc:  # noqa: BLE001 (driver errors: the server stopped, the query was cancelled)
                    log.warning("pgvector query failed: %s", type(exc).__name__)
                    self.close()
                    if fresh or attempt == 2:
                        self._fail("query_failed")
                        raise StoreUnavailable("query_failed") from None
        raise StoreUnavailable("query_failed")

    def _fail(self, reason):
        self.reason, self.failed_until = reason, time.monotonic() + RETRY_S

    def close(self):
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:  # noqa: BLE001
                pass
        self.conn, self.build = None, None

    def reset(self):
        with self.lock:
            self.close()
            self.failed_until, self.reason = 0.0, ""


STORE = _Store()


def settings() -> tuple[str, str]:
    backend = os.environ.get("SFR_RAG_BACKEND", "files").strip().lower() or "files"
    fallback = os.environ.get("SFR_RAG_FALLBACK", "files").strip().lower() or "files"
    if backend not in BACKENDS or fallback not in ("files", "none"):
        raise ValueError("SFR_RAG_BACKEND must be files or pgvector, and SFR_RAG_FALLBACK files or none")
    return backend, fallback
