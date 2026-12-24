"""The document index in PostgreSQL + pgvector (src/rag_store.py, db/schema_rag.sql, scripts/load_rag_pgvector.py).

Without a database: the text form of the vectors, the rows of a build, the settings, and the fallback to the files
(never silent). With the database (run scripts/load_rag_pgvector.py once; skipped otherwise): the stored copy equals
the files bit for bit, the search gives the same passages in the same order as with the files, the reader cannot write,
and a role that could write or an old copy is refused.
"""
import importlib.util

import numpy as np
import pytest

from src import rag, rag_store

needs_index = pytest.mark.skipif(not (rag.INDEX_DIR / "chunks.jsonl").exists() or importlib.util.find_spec("fastembed") is None,
                                 reason="RAG index or fastembed not available")
CLOSED_PORT = "1"                    # nothing listens there: a database that cannot be reached


def _live() -> bool:
    if importlib.util.find_spec("psycopg") is None or not (rag.INDEX_DIR / "chunks.jsonl").exists():
        return False
    try:
        with rag_store.connect("sfr_reader", options="-c default_transaction_read_only=on") as c:
            return c.execute("SELECT count(*) FROM rag.index_build WHERE is_active").fetchone()[0] == 1
    except Exception:  # noqa: BLE001
        return False


LIVE = _live()
needs_db = pytest.mark.skipif(not LIVE, reason="no PostgreSQL with an active rag build (scripts/load_rag_pgvector.py)")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for k in ("SFR_RAG_BACKEND", "SFR_RAG_FALLBACK"):
        monkeypatch.delenv(k, raising=False)
    rag_store.STORE.reset()
    yield
    rag_store.STORE.reset()


def test_vector_text_gives_every_float32_back():
    v = np.random.default_rng(0).standard_normal(384).astype("float32")
    back = np.array([float(x) for x in rag_store.vector_text(v)[1:-1].split(",")], dtype="float32")
    assert np.array_equal(back, v)


def test_settings_are_checked(monkeypatch):
    assert rag_store.settings() == ("files", "files")
    monkeypatch.setenv("SFR_RAG_BACKEND", "chroma")
    with pytest.raises(ValueError):
        rag_store.settings()


@needs_index
def test_build_rows_match_the_index_files():
    r = rag_store.build_rows()
    assert len(r["windows"]) == len(r["vectors"]) and len(r["passages"]) == len(set(p["chunk_id"] for p in r["passages"]))
    assert r["build"]["dimensions"] == 384 and r["build"]["embedding_model"] == rag.MODEL
    assert all(p["page"] or p["section"] for p in r["passages"])                    # every passage can be cited
    assert {d["doc_id"] for d in r["documents"]} == {p["doc_id"] for p in r["passages"]}


@needs_index
def test_files_are_the_default_and_say_so():
    r = rag.search_documents("What are the pillars of comprehensive school safety?", 2)
    assert r["index"]["store"] == {"requested": "files", "used": "files", "build_id": None, "fallback_reason": None}


@needs_index
def test_unreachable_database_falls_back_to_the_files_and_says_so(monkeypatch):
    q = "What are the pillars of comprehensive school safety?"
    files = rag.search_documents(q, 3)
    monkeypatch.setenv("SFR_RAG_BACKEND", "pgvector")
    monkeypatch.setenv("PGPORT", CLOSED_PORT)
    r = rag.search_documents(q, 3)
    assert r["index"]["store"]["used"] == "files" and r["index"]["store"]["fallback_reason"] == "no_connection"
    assert [p["chunk_id"] for p in r["passages"]] == [p["chunk_id"] for p in files["passages"]]
    from mcp_server.tools import library_tools as L
    t = L.search_documents(q, 3)
    assert t["ok"] and rag_store.FALLBACK_WARNING in t["warnings"]
    assert t["technical"]["index"]["store"]["fallback_reason"] == "no_connection"


@needs_index
def test_without_fallback_the_tool_reports_missing_data(monkeypatch):
    monkeypatch.setenv("SFR_RAG_BACKEND", "pgvector")
    monkeypatch.setenv("SFR_RAG_FALLBACK", "none")
    monkeypatch.setenv("PGPORT", CLOSED_PORT)
    with pytest.raises(rag_store.StoreUnavailable):
        rag.search_documents("What is surface runoff?", 3)
    from mcp_server import data
    from mcp_server.tools import library_tools as L
    with pytest.raises(data.DataUnavailable, match="no_connection"):   # the server turns it into data_unavailable
        L.search_documents("What is surface runoff?", 3)


# ------------------------------------------------------------------------------------------------ with the database

@needs_db
def test_stored_build_equals_the_files_bit_for_bit():
    with rag_store.connect("sfr_reader", options="-c default_transaction_read_only=on") as c:
        build = c.execute("SELECT build_id, embeddings_sha256 FROM rag.index_build WHERE is_active").fetchone()
        checks = rag_store.check(c, build[0])
    assert all(x["ok"] for x in checks), [x for x in checks if not x["ok"]]
    assert build[1] == rag_store.index_fingerprint()["embeddings"]


@needs_db
@pytest.mark.parametrize("q", ["ما هي العوامل المستخدمة في خريطة مؤشر خطر الفيضان في الضفة الغربية؟",
                               "What is surface runoff?", "ما الفرق بين الخطر والمخاطر؟", "How do I cook rice?"])
def test_pgvector_gives_the_same_answer_as_the_files(monkeypatch, q):
    files = rag.search_documents(q, 5)
    monkeypatch.setenv("SFR_RAG_BACKEND", "pgvector")
    monkeypatch.setenv("SFR_RAG_FALLBACK", "none")
    db = rag.search_documents(q, 5)
    assert db["index"]["store"]["used"] == "pgvector" and db["index"]["store"]["build_id"]
    assert db["status"] == files["status"]
    assert [p["chunk_id"] for p in db["passages"]] == [p["chunk_id"] for p in files["passages"]]
    assert all(abs(a["score"] - b["score"]) <= 1e-3 for a, b in zip(db["passages"], files["passages"]))   # shown rounded to 3


@needs_db
def test_reader_cannot_write():
    import psycopg
    with rag_store.connect("sfr_reader") as c:
        for sql in ("DELETE FROM rag.passage_window", "UPDATE rag.index_build SET is_active = false",
                    "CREATE TABLE rag.x (a int)"):
            with pytest.raises(psycopg.Error):
                c.execute(sql)
            c.rollback()


@needs_db
def test_a_role_that_could_write_or_an_old_copy_is_refused(monkeypatch):
    monkeypatch.setenv("SFR_RAG_BACKEND", "pgvector")
    monkeypatch.setenv("PGUSER", "sfr_loader")
    r = rag.search_documents("What is surface runoff?", 3)
    assert r["index"]["store"]["fallback_reason"] == "role_is_not_read_only"
    monkeypatch.delenv("PGUSER")
    rag_store.STORE.reset()
    real = rag_store.index_fingerprint()
    monkeypatch.setattr(rag_store, "index_fingerprint", lambda folder=None: {**real, "embeddings": "0" * 64})
    r = rag.search_documents("What is surface runoff?", 3)
    assert r["index"]["store"]["fallback_reason"] == "database_copy_is_out_of_date"
