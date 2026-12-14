"""Download the PDF documents of the RAG corpus into rag/corpus/ (Step 7.1, H8).

Usage:  python scripts/download_rag_corpus.py

Reads rag/corpus/manifest.json; downloads every PDF that is missing; checks that the file is a PDF.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "rag" / "corpus"


def main() -> int:
    man = json.loads((CORPUS / "manifest.json").read_text(encoding="utf-8"))
    bad = 0
    for d in man["documents"]:
        if d["type"] != "pdf":
            continue
        path = CORPUS / d["file"]
        if path.exists() and path.read_bytes()[:4] == b"%PDF":
            print(f"ok      {d['file']}")
            continue
        r = requests.get(d["url"], timeout=300, headers={"User-Agent": "Mozilla/5.0 (course project)"})
        if r.status_code != 200 or not r.content.startswith(b"%PDF"):
            print(f"FAILED  {d['file']} ({r.status_code}): download it by hand from {d['url']}")
            bad += 1
            continue
        path.write_bytes(r.content)
        print(f"saved   {d['file']} ({len(r.content) / 1e6:.1f} MB)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
