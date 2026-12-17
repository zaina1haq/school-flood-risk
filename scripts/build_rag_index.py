"""Build the RAG index (Step 7.1, H8): passages with page numbers + multilingual embeddings.

Usage:  python scripts/build_rag_index.py          (after scripts/download_rag_corpus.py)

Writes rag/index/chunks.jsonl, rag/index/embeddings.npy, rag/index/window_owner.npy and rag/index/index_meta.json
(with the SHA-256 of every corpus file, so search_documents can say when the documents changed after the build).
Rebuild whenever docs/METHODOLOGY.md, docs/TEAM_DECISIONS_2026-12-11.md, docs/DATA_SOURCES.md or a PDF changes.
The first run downloads the embedding model (about 240 MB) into the fastembed cache.
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import rag  # noqa: E402


def main() -> int:
    chunks = rag.build_chunks()
    texts, owner = [], []
    for i, c in enumerate(chunks):
        head = c["title"] + ". " + (c["section"] + ". " if c["section"] else "")
        for w in rag.windows(c["text"]):
            texts.append(head + w)
            owner.append(i)
    vectors = rag.embed(texts)
    rag.INDEX_DIR.mkdir(parents=True, exist_ok=True)
    with open(rag.INDEX_DIR / "chunks.jsonl", "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    np.save(rag.INDEX_DIR / "embeddings.npy", vectors.astype("float32"))
    np.save(rag.INDEX_DIR / "window_owner.npy", np.array(owner, dtype="int32"))
    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        commit = ""
    per_doc = Counter(c["doc_id"] for c in chunks)
    words = [len(c["text"].split()) for c in chunks]
    meta = {"built_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "git_commit": commit,
            "model": rag.MODEL, "dimensions": int(vectors.shape[1]), "passages": len(chunks), "windows": len(texts),
            "passages_per_document": dict(per_doc), "words_per_passage": {"min": min(words), "max": max(words),
                                                                          "mean": round(sum(words) / len(words))},
            "chunk_words": rag.CHUNK_WORDS, "bm25_weight": rag.BM25_WEIGHT, "no_match_score": rag.NO_MATCH_SCORE,
            "min_cosine": rag.MIN_COSINE,
            "corpus_hash_note": "SHA-256 of each corpus file; text files hashed with LF line endings (AUD2-F08)",
            "corpus": rag.corpus_fingerprint()}
    (rag.INDEX_DIR / "index_meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
