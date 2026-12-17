"""Document retrieval with page citations (Step 7.1, H8; brief M6).

Index: rag/index/ (built by scripts/build_rag_index.py from rag/corpus/manifest.json):
- chunks.jsonl      one passage per line: doc_id, title, citation, url, page (PDF page), page_label, section, text
- embeddings.npy    L2-normalised vectors of overlapping ~90-word windows of each passage (the model reads at most
                    128 tokens, so a 300-500-word passage is embedded window by window; a passage scores with its
                    best window). Multilingual model, so Arabic questions find English text.
- window_owner.npy  passage number of each window
- index_meta.json   model name, build time, documents, settings, and the SHA-256 of every corpus file
                    (`corpus`), so a search can say whether the documents changed after the index was built

`search_documents(query, k)` scores every passage with
    score = cosine(query, passage)  +  BM25_WEIGHT * normalised BM25 of the English query terms,
where an Arabic question is first expanded with a small, fixed glossary of the project's terms
(e.g. "جريان" -> "runoff"), so key words also match. If the best score is below NO_MATCH_SCORE the
answer is "no matching passage" instead of a weak citation.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np

from src import config

RAG_DIR = config.ROOT / "rag"
CORPUS_DIR = RAG_DIR / "corpus"
INDEX_DIR = RAG_DIR / "index"
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"   # 384-dim, ONNX via fastembed
CHUNK_WORDS = (300, 500)        # target passage length in words; never across a page or section
WINDOW_WORDS, WINDOW_STEP = 90, 60   # embedding windows inside a passage (model limit: 128 tokens)
BM25_WEIGHT = 0.35
NO_MATCH_SCORE = 0.62           # calibrated 14 Dec: off-topic questions scored <= 0.57, test questions >= 0.72
MIN_COSINE = 0.25               # a passage needs some semantic match even when words overlap

# Arabic terms of the project -> English words used in the documents (deterministic query expansion).
GLOSSARY = {
    "جريان": "runoff", "الجريان السطحي": "surface runoff direct runoff", "سيول": "flood flash flood runoff",
    "سيل": "flood flash flood", "فيضان": "flood flooding", "فيضانات": "floods flooding", "الفيضانات": "floods flooding",
    "مياه الأمطار": "rainfall stormwater", "أمطار": "rainfall rain", "مطر": "rain rainfall", "الأمطار": "rainfall rain",
    "مدرسة": "school", "مدارس": "schools", "المدارس": "schools", "طلاب": "students", "الطلبة": "students",
    "إخلاء": "evacuation evacuate", "الإخلاء": "evacuation", "إنذار مبكر": "early warning", "الإنذار المبكر": "early warning",
    "مؤشر خطر الفيضان": "flood hazard index FHI", "خطورة": "hazard", "خطر": "hazard risk", "مخاطر": "risks hazards",
    "تصنيف": "classification classes", "فئات": "classes", "منحدر": "slope", "الانحدار": "slope",
    "التربة": "soil", "رقم المنحنى": "curve number CN", "الاحتفاظ": "retention S", "التخزين": "storage retention S",
    "الاستخلاص الأولي": "initial abstraction Ia", "الفاقد الأولي": "initial abstraction Ia",
    "استخدامات الأراضي": "land use", "الغطاء الأرضي": "land cover", "تساقط": "rainfall precipitation",
    "حماية": "protection protect", "سلامة": "safety", "آمنة": "safe safety", "تقييم": "assessment",
    "عوامل": "factors", "أوزان": "weights AHP", "خريطة": "map mapping", "حدود": "limitations limits",
    "قيود": "limitations", "مصدر": "source", "بيانات": "data", "توقعات": "forecast", "التوقعات": "forecast",
    "الضفة الغربية": "West Bank", "نابلس": "Nablus", "تصريف": "drainage", "الأودية": "wadis valleys",
    "عمق": "depth", "سرعة": "velocity", "مبنى": "building", "الطابق": "floor", "موقع": "site location",
    # 17 Dec: terms of the documents added for concept coverage (UNISDR 2009 Arabic edition, NRCS NEH 630 ch. 10)
    "قابلية التضرر": "vulnerability", "الهشاشة": "vulnerability", "القابلية للتأثر": "vulnerability susceptibility",
    "القابلية": "susceptibility", "التعرض": "exposure", "الارتشاح": "infiltration", "التسرب": "infiltration",
    "الجريان المباشر": "direct runoff", "الاحتفاظ الأقصى": "potential maximum retention",
}
STOP = set("the of and a an to in for on by with is are be as or at from that this which it its was were can not "
           "what how why when where does do which who".split())


# ---------------------------------------------------------------- text and chunks

def tokens(text: str) -> list[str]:
    """Lower-case English/Latin word tokens without stop words (BM25 vocabulary)."""
    return [w for w in re.findall(r"[a-z][a-z0-9\-]+", text.lower()) if w not in STOP and len(w) > 1]


def expand_query(query: str) -> str:
    """Add the English glossary words for every Arabic project term found in the query."""
    q = re.sub(r"[ً-ْـ]", "", query)          # drop diacritics and tatweel
    extra = [en for ar, en in GLOSSARY.items() if ar in q]
    return query + (" " + " ".join(extra) if extra else "")


def clean_page_text(text: str) -> str:
    text = text.replace("­", "").replace("\r", "\n")
    text = re.sub(r"-\n(?=[a-z])", "", text)                    # re-join hyphenated words
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def split_words(text: str, lo: int = CHUNK_WORDS[0], hi: int = CHUNK_WORDS[1]) -> list[str]:
    """Split one page/section into passages of about lo-hi words, on paragraph or sentence breaks."""
    words = text.split()
    if len(words) <= hi:
        return [text] if words else []
    parts, cur = [], []
    for para in re.split(r"\n\n|(?<=[.!?])\s+", text):
        w = para.split()
        if cur and len(cur) + len(w) > hi and len(cur) >= lo:
            parts.append(" ".join(cur))
            cur = []
        cur.extend(w)
        while len(cur) > hi * 1.5:                              # a very long paragraph without breaks
            parts.append(" ".join(cur[:hi]))
            cur = cur[hi:]
    if cur:
        if parts and len(cur) < lo // 3:
            parts[-1] += " " + " ".join(cur)
        else:
            parts.append(" ".join(cur))
    return parts


def page_label(text: str) -> str:
    """Printed page number such as '5-34' at the top or bottom of a page, if the page has one."""
    m = (re.search(r"(?<![\d.])(\d{1,2}-\d{1,3})(?=\s*DESIGN GUIDE)", text)      # FEMA running header
         or re.match(r"\s*(\d{1,2}-\d{1,3})\b", text) or re.search(r"\b(\d{1,2}-\d{1,3})\s*$", text))
    return m.group(1) if m else ""


def pdf_chunks(doc: dict, path: Path) -> list[dict]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    first, last = (1, len(reader.pages)) if doc.get("pages", "all") == "all" else doc["pages"]
    out = []
    skips = [(re.compile(s["from"], re.M), re.compile(s["to"], re.M) if s.get("to") else None) for s in doc.get("skip", [])]
    skipping = None                                 # the `to` pattern (or False = to the end) while inside a skip
    for p in range(first, last + 1):
        raw = reader.pages[p - 1].extract_text() or ""
        page = raw
        if skipping is not None:                    # inside a left-out part: resume at its end heading, if any
            m = skipping.search(page) if skipping else None
            page, skipping = (page[m.start():], None) if m else ("", skipping)
        for start, end in skips:
            m = start.search(page) if skipping is None else None
            if m:
                rest = page[m.end():]
                m2 = end.search(rest) if end else None
                page = page[:m.start()] + ("\n" + rest[m2.start():] if m2 else "")
                skipping = None if m2 else (end or False)
        text = clean_page_text(page)
        for part in split_words(text):
            if len(part.split()) >= 25:                         # skip near-empty pages (figures, blank)
                out.append({"page": p, "page_label": page_label(raw), "section": "", "text": part})
    return out


def markdown_chunks(path: Path) -> list[dict]:
    out, heads, buf = [], {}, []

    def flush():
        body = clean_page_text("\n".join(buf))
        sec = " > ".join(heads[k] for k in sorted(heads))
        for part in split_words(body):
            if len(part.split()) >= 15:
                out.append({"page": None, "page_label": "", "section": sec, "text": part})

    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(#{1,3})\s+(.*)", line)
        if m:
            flush()
            buf = []
            level = len(m.group(1))
            heads = {k: v for k, v in heads.items() if k < level}
            heads[level] = m.group(2).strip()
        else:
            buf.append(line)
    flush()
    return out


def build_chunks(manifest_path: Path = CORPUS_DIR / "manifest.json") -> list[dict]:
    man = json.loads(manifest_path.read_text(encoding="utf-8"))
    chunks = []
    for d in man["documents"]:
        path = (manifest_path.parent / d["file"]).resolve()
        if not path.exists():
            raise FileNotFoundError(f"{d['id']}: {path} is missing (run scripts/download_rag_corpus.py)")
        parts = pdf_chunks(d, path) if d["type"] == "pdf" else markdown_chunks(path)
        for i, c in enumerate(parts):
            chunks.append({"chunk_id": f"{d['id']}#{i:04d}", "doc_id": d["id"], "title": d["title"],
                           "citation": d["citation"], "url": d["url"], **c})
    return chunks


def windows(text: str, size: int = WINDOW_WORDS, step: int = WINDOW_STEP) -> list[str]:
    """Overlapping word windows covering the whole passage."""
    w = text.split()
    if len(w) <= size:
        return [" ".join(w)]
    starts = list(range(0, len(w) - size + 1, step))
    if starts[-1] + size < len(w):
        starts.append(len(w) - size)
    return [" ".join(w[i:i + size]) for i in starts]


# ---------------------------------------------------------------- BM25

class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.len = np.array([len(d) for d in docs], dtype=float)
        self.avg = float(self.len.mean()) if len(docs) else 0.0
        self.tf = [Counter(d) for d in docs]
        df = Counter(w for d in docs for w in set(d))
        n = len(docs)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def scores(self, query: list[str]) -> np.ndarray:
        s = np.zeros(len(self.docs))
        for w in set(query):
            if w not in self.idf:
                continue
            tf = np.array([t.get(w, 0) for t in self.tf], dtype=float)
            s += self.idf[w] * tf * (self.k1 + 1) / (tf + self.k1 * (1 - self.b + self.b * self.len / self.avg))
        return s


# ---------------------------------------------------------------- index and search

def load_embedder(allow_download: bool = False, environ=None):
    """The fastembed model from the EXPLICIT cache folder of `src.model_cache` (AUD2-F01).

    allow_download=False (server, search): local files only, works offline; a model that is not
    provisioned raises ModelUnavailable (never a silent download during a user request).
    allow_download=True (provisioning, index build): downloads once into the same folder.
    """
    from src.model_cache import PROVISION_HINT, ModelUnavailable, describe, resolve_cache_dir
    cache_dir, source = resolve_cache_dir(environ)
    try:
        from fastembed import TextEmbedding
        return TextEmbedding(MODEL, cache_dir=str(cache_dir), local_files_only=not allow_download)
    except Exception as exc:          # fastembed raises ValueError / OSError / HF errors for a missing model
        how = "it could not be downloaded" if allow_download else f"run `{PROVISION_HINT}` once with internet"
        raise ModelUnavailable(f"embedding model {MODEL} is not available in {describe(cache_dir, source)} "
                               f"({exc.__class__.__name__}); {how}", cache_dir, source) from exc


@lru_cache(maxsize=1)
def _embedder(allow_download: bool = False):
    return load_embedder(allow_download)


def embed(texts: list[str], query: bool = False, allow_download: bool = True) -> np.ndarray:
    """Normalised vectors. Index building may download the model once; search uses local files only."""
    m = _embedder(allow_download)
    v = np.array(list(m.query_embed(texts) if query else m.embed(texts)), dtype="float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


class Index:
    def __init__(self, chunks: list[dict], vectors: np.ndarray, owner: np.ndarray | None = None, embed_query=None):
        self.chunks, self.vectors = chunks, vectors
        self.owner = np.arange(len(chunks)) if owner is None else np.asarray(owner)
        assert len(self.owner) == len(vectors) and (np.diff(self.owner) >= 0).all()
        self.starts = np.searchsorted(self.owner, np.arange(len(chunks)))
        self.bm25 = BM25([tokens(c["title"] + " " + c["section"] + " " + c["text"]) for c in chunks])
        self.embed_query = embed_query or (lambda q: embed([q], query=True, allow_download=False)[0])

    @classmethod
    def load(cls, folder: Path = INDEX_DIR) -> "Index":
        chunks = [json.loads(line) for line in (folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
        return cls(chunks, np.load(folder / "embeddings.npy"), np.load(folder / "window_owner.npy"))

    def search(self, query: str, k: int = 5, cosines: np.ndarray | None = None) -> dict:
        """`cosines`: best-window cosine of every passage computed elsewhere (pgvector, src/rag_store.py); the rest of
        the score, the limits and the result are the same."""
        if not query or not query.strip():
            return {"status": "no_matching_passage", "query": query, "passages": []}
        if cosines is None:
            q = self.embed_query(query)
            cos = np.maximum.reduceat(self.vectors @ q, self.starts)     # best window of each passage
        else:
            cos = np.asarray(cosines, dtype="float64")
            assert cos.shape == (len(self.chunks),)
        bm = self.bm25.scores(tokens(expand_query(query)))
        bm = bm / bm.max() if bm.max() > 0 else bm
        score = cos + BM25_WEIGHT * bm
        order = np.argsort(-score)[:k]
        best = order[0]
        if score[best] < NO_MATCH_SCORE or cos[best] < MIN_COSINE:
            return {"status": "no_matching_passage", "query": query, "best_score": round(float(score[best]), 3),
                    "passages": [],
                    "message_en": "No passage in the indexed documents answers this question well enough to cite.",
                    "message_ar": "لا يوجد مقطع في الوثائق المفهرسة يجيب عن هذا السؤال بشكل كافٍ للاستشهاد به."}
        out = []
        for i in order:
            if score[i] < NO_MATCH_SCORE:
                break
            c = self.chunks[i]
            where = (f"PDF p. {c['page']}" + (f" (printed p. {c['page_label']})" if c["page_label"] else "")
                     if c["page"] else f"section \"{c['section']}\"")
            out.append({"passage": c["text"], "doc_id": c["doc_id"], "title": c["title"], "citation": c["citation"],
                        "url": c["url"], "page": c["page"], "page_label": c["page_label"], "section": c["section"],
                        "cite": f"{c['citation']} {where}", "score": round(float(score[i]), 3),
                        "cosine": round(float(cos[i]), 3), "chunk_id": c["chunk_id"]})
        return {"status": "ok", "query": query, "passages": out}


@lru_cache(maxsize=1)
def _index() -> Index:
    return Index.load()


def search_documents(query: str, k: int = 5) -> dict:
    """Top-k passages with document, page (or section) and citation; or status 'no_matching_passage'.
    Every result carries `index`: when the index was built and whether the corpus changed since (index_status), and
    `index.store`: whether the cosines came from the files or from pgvector (SFR_RAG_BACKEND, src/rag_store.py).
    With SFR_RAG_FALLBACK=none a pgvector failure raises rag_store.StoreUnavailable instead of using the files."""
    if not (INDEX_DIR / "chunks.jsonl").exists():
        return {"status": "index_missing", "message_en": "Build the index: python scripts/build_rag_index.py"}
    from src import rag_store
    idx = _index()
    backend, fallback = rag_store.settings()
    store = {"requested": backend, "used": "files", "build_id": None, "fallback_reason": None}
    cos = None
    if backend == "pgvector" and query and query.strip():
        try:
            cos, store["build_id"] = rag_store.STORE.cosines(idx.embed_query(query), len(idx.chunks))
            store["used"] = "pgvector"
        except rag_store.StoreUnavailable as exc:
            if fallback == "none":
                raise
            store["fallback_reason"] = exc.reason
    return {**idx.search(query, k, cosines=cos), "index": {**index_status(), "store": store}}


# ---------------------------------------------------------------- index freshness (audit AUD2-F08, 16 Dec)

TEXT_TYPES = ("markdown",)


def file_sha256(path: Path, text: bool = False) -> str:
    """SHA-256 of a file. Text files are hashed with LF line endings, so a Windows checkout (CRLF) of the same
    document gives the same value."""
    data = Path(path).read_bytes()
    if text:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def corpus_files(manifest_path: Path = CORPUS_DIR / "manifest.json") -> dict:
    """doc_id -> (path, is_text) for every document of the manifest, plus the manifest itself."""
    man = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    out = {"_manifest": (Path(manifest_path).resolve(), True)}
    for d in man["documents"]:
        out[d["id"]] = ((Path(manifest_path).parent / d["file"]).resolve(), d["type"] in TEXT_TYPES)
    return out


def _rel(path: Path) -> str:
    try:
        return path.relative_to(config.ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def corpus_fingerprint(manifest_path: Path = CORPUS_DIR / "manifest.json") -> dict:
    """What the index is built from: {doc_id: {file, sha256, bytes}} (text files hashed with LF endings)."""
    out = {}
    for doc_id, (path, is_text) in corpus_files(manifest_path).items():
        out[doc_id] = {"file": _rel(path), "sha256": file_sha256(path, is_text), "bytes": path.stat().st_size}
    return out


_STATUS_CACHE: dict = {}


def index_status(folder: Path = INDEX_DIR, manifest_path: Path = CORPUS_DIR / "manifest.json") -> dict:
    """When the index was built and whether the corpus changed since (documents edited, added or missing).
    Files are re-hashed only when their size or modification time changed, so this is cheap per search."""
    meta_path = Path(folder) / "index_meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    out = {"index_built_utc": meta.get("built_utc"), "git_commit": meta.get("git_commit"),
           "passages": meta.get("passages"), "corpus_recorded": bool(meta.get("corpus"))}
    if not meta.get("corpus"):
        return {**out, "corpus_changed": None,
                "note": "index built before 16 Dec: corpus hashes not recorded; rebuild with scripts/build_rag_index.py"}
    try:
        files = corpus_files(manifest_path)
    except (OSError, ValueError, KeyError):
        return {**out, "corpus_changed": None, "note": "corpus manifest missing or unreadable"}
    stats = tuple((d, p.stat().st_size, p.stat().st_mtime_ns) if p.exists() else (d, None, None)
                  for d, (p, _) in sorted(files.items()))
    key = (str(meta_path), meta_path.stat().st_mtime_ns, stats)
    if key not in _STATUS_CACHE:
        recorded = meta["corpus"]
        changed = sorted(d for d, (p, is_text) in files.items()
                         if d in recorded and p.exists() and file_sha256(p, is_text) != recorded[d]["sha256"])
        missing = sorted(d for d, (p, _) in files.items() if not p.exists())
        added = sorted(d for d in files if d not in recorded)
        removed = sorted(d for d in recorded if d not in files)
        _STATUS_CACHE.clear()
        _STATUS_CACHE[key] = {"corpus_changed": bool(changed or missing or added or removed),
                              "changed_documents": changed, "missing_documents": missing,
                              "added_documents": added, "removed_documents": removed}
    return {**out, **_STATUS_CACHE[key]}
