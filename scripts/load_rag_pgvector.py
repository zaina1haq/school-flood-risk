"""Copy the document index into PostgreSQL + pgvector (schema `rag`) and prove that the search gives the same answer.

Usage (after scripts/create_database.py and `CREATE EXTENSION vector;` as postgres, docs/PGVECTOR_PLAN.md):
    .venv\\Scripts\\python scripts\\load_rag_pgvector.py              copy rag/index/ as a new build and make it active
    .venv\\Scripts\\python scripts\\load_rag_pgvector.py --rebuild    drop every stored build first, then copy
    .venv\\Scripts\\python scripts\\load_rag_pgvector.py --check      compare the active build with the files, and the
                                                                      search with pgvector with the search with the files

The copy is written as sfr_loader in one transaction; the search is checked as sfr_reader, like the MCP server.
Passwords come from your own pgpass file (scripts/create_database.py wrote them); none is in the project.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import rag, rag_store  # noqa: E402


def questions() -> list[str]:
    """The development benchmark, its off-topic questions and the held-out set (rag/eval/heldout_v1.json)."""
    sys.path.insert(0, str(ROOT / "tests"))
    import test_rag as t  # noqa: E402
    held = json.loads((rag.RAG_DIR / "eval" / "heldout_v1.json").read_text(encoding="utf-8"))["questions"]
    return [q for q, _ in t.QUESTIONS] + list(t.OFF_TOPIC) + [q["q"] for q in held]


def same_answers(qs: list[str], k: int = 5) -> list[dict]:
    """Search every question with the files and with pgvector; same status, same passages in the same order,
    scores within 1e-6."""
    idx = rag._index()
    rag_store.STORE.reset()
    out = []
    for q in qs:
        cos, build = rag_store.STORE.cosines(idx.embed_query(q), len(idx.chunks))
        a, b = idx.search(q, k), idx.search(q, k, cosines=cos)
        ids_a, ids_b = [p["chunk_id"] for p in a["passages"]], [p["chunk_id"] for p in b["passages"]]
        diff = max([abs(x["score"] - y["score"]) for x, y in zip(a["passages"], b["passages"])] or [0.0])
        full = idx.vectors @ idx.embed_query(q)
        cos_files = np.maximum.reduceat(full, idx.starts)
        out.append({"question": q, "status_same": a["status"] == b["status"], "passages_same": ids_a == ids_b,
                    "max_cosine_difference": float(np.abs(cos_files - cos).max()), "max_shown_score_difference": diff,
                    "build_id": build})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--inactive", action="store_true", help="store the build without making it the active one")
    args = ap.parse_args()
    if not args.check:
        with rag_store.connect("sfr_loader") as conn:
            r = rag_store.load(conn, rebuild=args.rebuild, activate=not args.inactive)
        for c in r["checks"]:
            print(f"{'ok  ' if c['ok'] else 'FAIL'} {c['check']}" + (f": {c['database']}" if c["database"] is not None else ""))
        print(f"build {r['build_id']} stored" + ("" if args.inactive else " and active"))
    with rag_store.connect("sfr_reader") as conn:
        build = conn.execute("SELECT build_id FROM rag.index_build WHERE is_active").fetchone()
        if not build:
            print("no active build")
            return 1
        checks = rag_store.check(conn, build[0])
    for c in checks:
        print(f"{'ok  ' if c['ok'] else 'FAIL'} {c['check']} (active build {build[0]}, read as sfr_reader)")
    res = same_answers(questions())
    bad = [r for r in res if not (r["status_same"] and r["passages_same"] and r["max_cosine_difference"] < 1e-6)]
    worst = max(r["max_cosine_difference"] for r in res)
    print(f"{'ok  ' if not bad else 'FAIL'} same answers with pgvector and with the files: {len(res) - len(bad)} of {len(res)} "
          f"questions (largest cosine difference {worst:.1e})")
    for r in bad[:10]:
        print("   ", json.dumps(r, ensure_ascii=False))
    return 0 if not bad and all(c["ok"] for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
