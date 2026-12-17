"""Compare embedding models for the document search (Zaina's plan of 16 Dec, item 2): MiniLM (current) vs multilingual-e5-base.

Usage:  python scripts/compare_embeddings.py [--models minilm,e5-fp32,e5-qint8,e5-fp32-w250] [--cache DIR]
                                            [--index rag/index] [--out results/embedding_comparison]

Fair by construction:
- the SAME passages for every model: rag/index/chunks.jsonl (the current index), so only the embedding changes;
- the same windows (90 words, step 60) and the same "title. section." head, unless a variant says otherwise
  (`e5-fp32-w250`: 250-word windows, because e5 reads 512 tokens and MiniLM only 128);
- e5 gets its required prefixes: "query: " for questions, "passage: " for passages (model card);
- the same score as today: best-window cosine + BM25_WEIGHT x normalised BM25 (src/rag.py), and cosine alone;
- the no-match limit of each model is calibrated on the DEVELOPMENT set (the 10 benchmark questions and 4 off-topic
  questions of tests/test_rag.py) with the rule used on 14 Dec (midway between the best off-topic score and the
  lowest top score of a benchmark question), then tested on the HELD-OUT set rag/eval/heldout_v1.json, which no
  model had seen when it was written.

Nothing in src/rag.py or rag/index/ changes. Results: results/embedding_comparison/.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import rag  # noqa: E402

OUT = ROOT / "results" / "embedding_comparison"
HELDOUT = ROOT / "rag" / "eval" / "heldout_v1.json"
E5_REPO, E5_REVISION = "intfloat/multilingual-e5-base", "d128750597153bb5987e10b1c3493a34e5a4502a"

MODELS = {
    "minilm": dict(name=rag.MODEL, custom=None, dim=384, q_prefix="", p_prefix="", window=(90, 60),
                   label="paraphrase-multilingual-MiniLM-L12-v2 (current, ONNX quantized, 128 tokens)"),
    "e5-fp32": dict(name=f"{E5_REPO}#fp32", custom="onnx/model.onnx", dim=768, q_prefix="query: ",
                    p_prefix="passage: ", window=(90, 60), label="multilingual-e5-base, ONNX fp32, same windows"),
    "e5-qint8": dict(name=f"{E5_REPO}#qint8", custom="onnx/model_qint8_avx512_vnni.onnx", dim=768, q_prefix="query: ",
                     p_prefix="passage: ", window=(90, 60), label="multilingual-e5-base, ONNX int8, same windows"),
    "e5-fp32-w250": dict(name=f"{E5_REPO}#fp32", custom="onnx/model.onnx", dim=768, q_prefix="query: ",
                         p_prefix="passage: ", window=(250, 200), label="multilingual-e5-base, ONNX fp32, 250-word windows"),
}


def load_model(cfg: dict, cache: Path):
    from fastembed import TextEmbedding
    if cfg["custom"]:
        from fastembed.common.model_description import ModelSource, PoolingType
        known = {m["model"] for m in TextEmbedding.list_supported_models()}
        if cfg["name"] not in known:
            TextEmbedding.add_custom_model(model=cfg["name"], pooling=PoolingType.MEAN, normalization=True,
                                           sources=ModelSource(hf=E5_REPO), dim=cfg["dim"], model_file=cfg["custom"],
                                           license="mit", description="intfloat/multilingual-e5-base")
        return TextEmbedding(cfg["name"], cache_dir=str(cache))
    from src.model_cache import resolve_cache_dir
    return TextEmbedding(cfg["name"], cache_dir=str(resolve_cache_dir()[0]), local_files_only=True)


def norm(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype="float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def build(cfg: dict, model, chunks: list[dict]) -> tuple[np.ndarray, np.ndarray, float]:
    texts, owner = [], []
    for i, c in enumerate(chunks):
        head = c["title"] + ". " + (c["section"] + ". " if c["section"] else "")
        for w in rag.windows(c["text"], *cfg["window"]):
            texts.append(cfg["p_prefix"] + head + w)
            owner.append(i)
    t = time.perf_counter()
    vecs = norm(list(model.embed(texts, batch_size=16)))
    return vecs, np.array(owner, dtype="int32"), time.perf_counter() - t


def relevant(passage: dict, gold: list[dict]) -> bool:
    for g in gold:
        if passage["doc_id"] != g["doc"]:
            continue
        if "pages" in g and passage["page"] in g["pages"]:
            return True
        if "contains" in g and g["contains"].lower() in passage["text"].lower():
            return True
    return False


def dev_set():
    """The 10 benchmark questions and 4 off-topic questions of tests/test_rag.py (development data)."""
    sys.path.insert(0, str(ROOT / "tests"))
    import test_rag as t  # noqa: E402
    gold = []
    for q, exp in t.QUESTIONS:
        g = []
        for doc, want in exp.items():
            g.append({"doc": doc, "pages": sorted(want)} if isinstance(want, set) else
                     {"doc": doc, "contains": want} if isinstance(want, str) else {"doc": doc, "contains": ""})
        gold.append({"id": f"DEV-{len(gold) + 1}", "q": q, "gold": g, "category": "answerable"})
    return gold + [{"id": f"DEV-O{i + 1}", "q": q, "category": "off_topic"} for i, q in enumerate(t.OFF_TOPIC)]


def evaluate(index: rag.Index, questions: list[dict], bm25_weight: float) -> list[dict]:
    rows = []
    for q in questions:
        t = time.perf_counter()
        qv = index.embed_query(q["q"])
        ms = (time.perf_counter() - t) * 1000
        cos = np.maximum.reduceat(index.vectors @ qv, index.starts)
        bm = index.bm25.scores(rag.tokens(rag.expand_query(q["q"])))
        bm = bm / bm.max() if bm.max() > 0 else bm
        score = cos + bm25_weight * bm
        order = np.argsort(-score)
        rank = None
        if q.get("gold"):
            for r, i in enumerate(order[:20], 1):
                if relevant(index.chunks[i], q["gold"]):
                    rank = r
                    break
        top = index.chunks[order[0]]
        rows.append({"id": q["id"], "lang": q.get("lang", "ar" if any("\u0600" <= ch <= "\u06ff" for ch in q["q"]) else "en"),
                     "category": q["category"], "rank": rank, "best_score": float(score[order[0]]),
                     "best_cosine": float(cos[order[0]]), "top1": f"{top['doc_id']}:{top['page'] or top['section'][-30:]}",
                     "top1_doc_ok": bool(q.get("gold")) and any(g["doc"] == top["doc_id"] for g in q["gold"]),
                     "query_ms": ms})
    return rows


def calibrate(dev_rows: list[dict]) -> dict:
    ans = [r["best_score"] for r in dev_rows if r["category"] == "answerable"]
    off = [r["best_score"] for r in dev_rows if r["category"] == "off_topic"]
    cos_off = [r["best_cosine"] for r in dev_rows if r["category"] == "off_topic"]
    return {"no_match_score": round((max(off) + min(ans)) / 2, 3), "dev_max_off_topic": round(max(off), 3),
            "dev_min_answerable": round(min(ans), 3), "dev_gap": round(min(ans) - max(off), 3),
            "dev_max_off_topic_cosine": round(max(cos_off), 3)}


def summary(rows: list[dict], limit: float, min_cos: float) -> dict:
    out = {}
    for lang in ("all", "ar", "en"):
        a = [r for r in rows if r["category"] == "answerable" and (lang == "all" or r["lang"] == lang)]
        if not a:
            continue
        kept = [r for r in a if r["best_score"] >= limit and r["best_cosine"] >= min_cos]
        out[lang] = {"n": len(a),
                     "hit@1": round(sum(r["rank"] == 1 for r in a) / len(a), 3),
                     "hit@3": round(sum((r["rank"] or 99) <= 3 for r in a) / len(a), 3),
                     "hit@5": round(sum((r["rank"] or 99) <= 5 for r in a) / len(a), 3),
                     "mrr@10": round(sum(1 / r["rank"] for r in a if r["rank"] and r["rank"] <= 10) / len(a), 3),
                     "top1_document_ok": round(sum(r["top1_doc_ok"] for r in a) / len(a), 3),
                     "answered_at_limit": round(len(kept) / len(a), 3),
                     "answered_and_hit@3": round(sum((r["rank"] or 99) <= 3 for r in kept) / len(a), 3)}
    for cat in ("off_topic", "in_domain_unanswerable", "concept_gap"):
        c = [r for r in rows if r["category"] == cat]
        if c:
            out[cat] = {"n": len(c), "refused_at_limit": sum(r["best_score"] < limit or r["best_cosine"] < min_cos for r in c),
                        "max_score": round(max(r["best_score"] for r in c), 3)}
            if cat == "concept_gap":            # these have gold since the sources of 17 Dec were read (heldout_v1.json note)
                out[cat]["hit@3"] = round(sum((r["rank"] or 99) <= 3 for r in c) / len(c), 3)
                out[cat]["answered_and_hit@3"] = round(sum((r["rank"] or 99) <= 3 and r["best_score"] >= limit and
                                                           r["best_cosine"] >= min_cos for r in c) / len(c), 3)
    a = [r["best_score"] for r in rows if r["category"] == "answerable"]
    o = [r["best_score"] for r in rows if r["category"] == "off_topic"]
    out["separation"] = {"answerable_top_scores_above_every_off_topic": round(sum(x > max(o) for x in a) / len(a), 3),
                         "min_answerable": round(min(a), 3), "max_off_topic": round(max(o), 3)}
    out["query_ms_median"] = round(statistics.median(r["query_ms"] for r in rows), 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="minilm,e5-qint8,e5-fp32,e5-fp32-w250")
    ap.add_argument("--cache", default=os.environ.get("SFR_E5_CACHE", str(ROOT / "data" / "external" / "e5_cache")))
    ap.add_argument("--index", default=str(rag.INDEX_DIR), help="index folder whose chunks.jsonl gives the passages")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    cache, index_dir, out = Path(args.cache), Path(args.index), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    chunks = [json.loads(x) for x in (index_dir / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    held = json.loads(HELDOUT.read_text(encoding="utf-8"))["questions"]
    dev = dev_set()
    report, all_rows = {"index": str(index_dir.relative_to(ROOT)) if index_dir.is_relative_to(ROOT) else str(index_dir),
                        "passages": len(chunks), "heldout_questions": len(held), "dev_questions": len(dev),
                        "e5_revision": E5_REVISION, "models": {}}, []
    for key in args.models.split(","):
        cfg = MODELS[key]
        t = time.perf_counter()
        model = load_model(cfg, cache)
        load_s = time.perf_counter() - t
        vecs, owner, build_s = build(cfg, model, chunks)
        if key == "minilm":                                  # same vectors as the shipped index (sanity check)
            shipped = np.load(index_dir / "embeddings.npy")
            same = shipped.shape == vecs.shape and float(np.abs(shipped - vecs).max()) < 1e-5
            report["minilm_equals_shipped_index"] = same
        prefix = cfg["q_prefix"]
        index = rag.Index(chunks, vecs, owner, embed_query=lambda q, m=model, p=prefix: norm(list(m.embed([p + q])))[0])
        entry = {"label": cfg["label"], "dimensions": int(vecs.shape[1]), "windows": int(len(vecs)),
                 "window_words": cfg["window"], "load_s": round(load_s, 1), "index_build_s": round(build_s, 1)}
        for mode, w in (("hybrid", rag.BM25_WEIGHT), ("cosine_only", 0.0)):
            cal = calibrate(evaluate(index, dev, w))
            rows = evaluate(index, held, w)
            entry[mode] = {"calibration_on_dev": cal, "heldout": summary(rows, cal["no_match_score"], rag.MIN_COSINE)}
            if key == "minilm" and mode == "hybrid":
                entry[mode]["heldout_at_current_limits"] = summary(rows, rag.NO_MATCH_SCORE, rag.MIN_COSINE)
            for r in rows:
                all_rows.append({"model": key, "mode": mode, **r})
        report["models"][key] = entry
        print(key, json.dumps(entry["hybrid"]["heldout"]["all"]), flush=True)
    (out / "summary.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    import csv
    with open(out / "per_question.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0]))
        w.writeheader()
        w.writerows(all_rows)
    print(json.dumps(report, indent=1, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
