"""Provision the document-search embedding model once (AUD2-F01), then check that it loads OFFLINE.

    python scripts/provision_rag_model.py            # download if missing (internet needed once), then check
    python scripts/provision_rag_model.py --check    # only check: loads with local files only, no network

The folder is resolved by `src.model_cache.resolve_cache_dir` ($SFR_MODEL_CACHE, else
$FASTEMBED_CACHE_PATH, else the platform user cache folder). The MCP server uses the same rule and
never downloads during a request. Exit code 0 = the model loads offline from that folder; 1 = not.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src import rag  # noqa: E402
from src.model_cache import ModelUnavailable, describe, resolve_cache_dir  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="do not download; only test an offline load")
    args = ap.parse_args(argv)
    folder, source = resolve_cache_dir()
    print(f"model: {rag.MODEL}\ncache folder: {describe(folder, source)} -> {folder}")
    try:
        if not args.check:
            rag.load_embedder(allow_download=True)
        m = rag.load_embedder(allow_download=False)            # the server's way: local files only
        v = list(m.query_embed(["flood"]))[0]
    except ModelUnavailable as exc:
        print(f"NOT AVAILABLE: {exc}")
        return 1
    print(f"OK: loads with local files only (vector length {len(v)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
