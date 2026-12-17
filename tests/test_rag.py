"""Step 7.1 (H8): tests for src/rag.py. Unit tests need no model; the retrieval test needs the built index."""
import importlib.util
import json
import re

import numpy as np
import pytest

from src import rag


def test_split_words_keeps_passages_between_limits():
    text = " ".join(f"w{i}." for i in range(1200))
    parts = rag.split_words(text)
    assert sum(len(p.split()) for p in parts) == 1200            # nothing lost
    assert all(len(p.split()) <= int(rag.CHUNK_WORDS[1] * 1.5) for p in parts)
    assert rag.split_words("short page") == ["short page"] and rag.split_words("") == []


def test_windows_cover_the_whole_passage():
    words = [f"x{i}" for i in range(250)]
    w = rag.windows(" ".join(words))
    covered = set(" ".join(w).split())
    assert covered == set(words) and all(len(x.split()) <= rag.WINDOW_WORDS for x in w)
    assert rag.windows("a b c") == ["a b c"]


@pytest.mark.parametrize("text, label", [
    ("MAKING SCHOOLS SAFE FROM FLOODING 5 5-45DESIGN GUIDE FOR IMPROVING", "5-45"),
    ("5-48 DESIGN GUIDE FOR IMPROVING SCHOOL SAFETY", "5-48"),
    ("An - Najah Univ. J. Res. (N. Sc.) Vol. 33(1), 2019", ""),
])
def test_page_label(text, label):
    assert rag.page_label(text) == label


def test_arabic_query_expansion():
    q = rag.expand_query("متى يبدأ الجريان السطحي في المدارس؟")
    assert "runoff" in q and "schools" in q
    assert rag.expand_query("How is FHI classified?") == "How is FHI classified?"


def test_markdown_chunks_carry_sections(tmp_path):
    md = tmp_path / "d.md"
    md.write_text("# Title\nintro " + "word " * 30 + "\n## Part A\n" + "alpha " * 40 + "\n## Part B\n" + "beta " * 40,
                  encoding="utf-8")
    c = rag.markdown_chunks(md)
    assert [x["section"] for x in c] == ["Title", "Title > Part A", "Title > Part B"]
    assert all(x["page"] is None for x in c)


def _fake_index():
    chunks = [{"chunk_id": f"d#{i}", "doc_id": "d", "title": "T", "citation": "C", "url": "u", "page": i + 1,
               "page_label": "", "section": "", "text": t} for i, t in enumerate(
        ["initial abstraction Ia equals 0.2 S before runoff starts", "school evacuation and early warning",
         "football results and transfer news"])]
    vecs = np.eye(3, dtype="float32")
    owner = np.array([0, 1, 2])
    q_vec = {"runoff": np.array([1, 0, 0], "float32"), "evacuation": np.array([0, 1, 0], "float32")}
    return rag.Index(chunks, vecs, owner, embed_query=lambda q: q_vec.get(q.split()[0], np.zeros(3, "float32")))


def test_search_returns_page_citation_and_no_match():
    idx = _fake_index()
    r = idx.search("runoff Ia", k=2)
    assert r["status"] == "ok" and r["passages"][0]["page"] == 1 and "PDF p. 1" in r["passages"][0]["cite"]
    assert idx.search("evacuation plan", k=1)["passages"][0]["page"] == 2
    assert idx.search("recipe for cake", k=3)["status"] == "no_matching_passage"
    assert idx.search("   ")["status"] == "no_matching_passage"


def test_best_window_scores_the_passage():
    chunks = [{"chunk_id": "a", "doc_id": "a", "title": "", "citation": "", "url": "", "page": 1, "page_label": "",
               "section": "", "text": "x"}, {"chunk_id": "b", "doc_id": "b", "title": "", "citation": "", "url": "",
               "page": 2, "page_label": "", "section": "", "text": "y"}]
    vecs = np.array([[0, 1], [0.9, 0.1], [0.6, 0.8]], "float32")       # passage a has 2 windows, b has 1
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    idx = rag.Index(chunks, vecs, np.array([0, 0, 1]), embed_query=lambda q: np.array([1, 0], "float32"))
    assert idx.search("q", k=1)["passages"][0]["doc_id"] == "a"          # its second window wins


# --- retrieval test on the real index (10 questions, 6 Arabic) ------------------------------------------

needs_index = pytest.mark.skipif(not (rag.INDEX_DIR / "chunks.jsonl").exists()
                                 or importlib.util.find_spec("fastembed") is None,
                                 reason="RAG index or fastembed not available")

QUESTIONS = [
    ("ما هي العوامل المستخدمة في خريطة مؤشر خطر الفيضان في الضفة الغربية؟", {"shadeed_2019": {7, 8, 9, 11}}),
    ("How were the flood hazard index classes defined?", {"shadeed_2019": {7, 12}, "project_methodology": None}),
    ("متى يبدأ الجريان السطحي حسب طريقة SCS-CN؟", {"shadeed_2023": {3}, "project_methodology": None}),
    ("What return periods were used to estimate extreme floods in West Bank catchments?", {"shadeed_2023": {4, 10, 11}}),
    ("كيف نحدد مخاطر الفيضانات في موقع المدرسة؟", {"fema_p424_ch5": {183, 195}}),
    ("ما الأضرار التي يسببها الفيضان لمباني المدارس؟", {"fema_p424_ch5": set(range(184, 195))}),
    ("ما دور الإنذار المبكر والإخلاء في سلامة المدارس؟", {"gadrrres_cssf_2022": {9, 10, 13}}),
    ("What are the pillars of comprehensive school safety?", {"gadrrres_cssf_2022": {5, 10, 12, 14, 16}}),
    ("هل عدم وجود جريان سطحي في النموذج يعني أن المدرسة آمنة؟", {"project_methodology": "guarantee",
                                                               "project_team_decisions": "guarantee"}),
    ("Where do the school locations come from and what is their licence?", {"project_data_sources": None}),
]
OFF_TOPIC = ["What is the capital of France?", "وصفة الكنافة النابلسية", "كم سعر الذهب اليوم؟", "How do I cook rice?"]


def _hit(passages, expected):
    for p in passages:
        want = expected.get(p["doc_id"], False)
        if want is None or (isinstance(want, set) and p["page"] in want) or \
           (isinstance(want, str) and want in p["passage"].lower()):
            return True
    return False


@needs_index
def test_retrieval_8_of_10_in_top_3():
    hits = [_hit(rag.search_documents(q, 3)["passages"], exp) for q, exp in QUESTIONS]
    assert sum(hits) >= 8, hits


@needs_index
@pytest.mark.parametrize("q", OFF_TOPIC)
def test_off_topic_gives_no_passage(q):
    assert rag.search_documents(q, 3)["status"] == "no_matching_passage"


@needs_index
def test_index_files_agree():
    chunks = (rag.INDEX_DIR / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    owner = np.load(rag.INDEX_DIR / "window_owner.npy")
    vecs = np.load(rag.INDEX_DIR / "embeddings.npy")
    assert len(owner) == len(vecs) and owner.max() == len(chunks) - 1
    assert np.allclose(np.linalg.norm(vecs, axis=1), 1, atol=1e-4)
    for line in chunks:
        c = json.loads(line)
        assert c["page"] or c["section"]                                     # every passage can be cited


# ---------------------------------------------------------------- index freshness and reference lists (16 Dec)

def test_file_sha256_ignores_line_endings(tmp_path):
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    a.write_bytes(b"# T\nline one\nline two\n")
    b.write_bytes(b"# T\r\nline one\r\nline two\r\n")                   # same document checked out on Windows
    assert rag.file_sha256(a, text=True) == rag.file_sha256(b, text=True)
    assert rag.file_sha256(a) != rag.file_sha256(b)                      # PDFs are hashed as they are


def test_index_status_names_changed_documents(tmp_path):
    corpus, index = tmp_path / "corpus", tmp_path / "index"
    corpus.mkdir(), index.mkdir()
    (corpus / "notes.md").write_text("# Notes\n" + "word " * 40, encoding="utf-8")
    man = corpus / "manifest.json"
    man.write_text(json.dumps({"documents": [{"id": "notes", "file": "notes.md", "type": "markdown"}]}), encoding="utf-8")
    (index / "index_meta.json").write_text(json.dumps({"built_utc": "2026-12-16T00:00:00Z",
                                                       "corpus": rag.corpus_fingerprint(man)}), encoding="utf-8")
    st = rag.index_status(index, man)
    assert st["corpus_recorded"] and st["corpus_changed"] is False and st["index_built_utc"] == "2026-12-16T00:00:00Z"
    (corpus / "notes.md").write_text("# Notes\n" + "other " * 40, encoding="utf-8")
    st = rag.index_status(index, man)
    assert st["corpus_changed"] is True and st["changed_documents"] == ["notes"]
    (index / "index_meta.json").write_text(json.dumps({"built_utc": "x"}), encoding="utf-8")   # old index
    assert rag.index_status(index, man)["corpus_changed"] is None


needs_pdfs = pytest.mark.skipif(not (rag.CORPUS_DIR / "shadeed_2023.pdf").exists(), reason="RAG PDFs not on this machine")


@needs_pdfs
def test_reference_lists_are_left_out():
    chunks = rag.build_chunks()
    pages = {d: {c["page"] for c in chunks if c["doc_id"] == d} for d in ("shadeed_2019", "shadeed_2023", "fema_p424_ch5")}
    assert max(pages["shadeed_2019"]) <= 18 and max(pages["shadeed_2023"]) <= 14           # references start there
    assert not pages["fema_p424_ch5"] & {234, 235} and {236, 237} <= pages["fema_p424_ch5"]  # 5.7 out, 5.8 glossary in
    assert not any(re.search(r"Ojha, C\.S\. \(2022\)|ASCE, 2005b", c["text"]) for c in chunks)


@needs_index
def test_search_reports_index_freshness():
    r = rag.search_documents("What are the pillars of comprehensive school safety?", 2)
    assert r["index"]["corpus_recorded"] and r["index"]["corpus_changed"] is False


# --- held-out evaluation set and the documents added on 17 Dec (no model needed) ------------------------------

def test_concept_terms_of_the_new_documents_expand():
    assert "vulnerability" in rag.expand_query("ما تعريف الهشاشة؟")
    assert "exposure" in rag.expand_query("ما معنى التعرض للخطر؟")
    assert "infiltration" in rag.expand_query("ما هو الارتشاح؟")


def test_heldout_set_is_consistent_with_the_corpus():
    man = json.loads((rag.CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in man["documents"]}
    held = json.loads((rag.RAG_DIR / "eval" / "heldout_v1.json").read_text(encoding="utf-8"))["questions"]
    assert len({q["id"] for q in held}) == len(held) == 65
    kinds = {q["category"] for q in held}
    assert kinds == {"answerable", "off_topic", "in_domain_unanswerable", "concept_gap"}
    for q in held:
        assert (q["lang"] == "ar") == bool(re.search("[\u0600-\u06ff]", q["q"])), q["id"]
        assert ("gold" in q) == (q["category"] in ("answerable", "concept_gap")), q["id"]
        for g in q.get("gold", []):
            d = docs[g["doc"]]
            assert ("pages" in g) == (d["type"] == "pdf"), q["id"]
            if "pages" in g and d.get("pages", "all") != "all":
                assert all(d["pages"][0] <= p <= d["pages"][1] for p in g["pages"]), q["id"]
    held_text = {q["q"] for q in held}
    import tests.test_rag as me  # the benchmark questions are development data, never part of the held-out set
    assert not held_text & ({q for q, _ in me.QUESTIONS} | set(me.OFF_TOPIC))


def test_new_documents_have_source_and_licence():
    man = json.loads((rag.CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    new = {d["id"]: d for d in man["documents"] if d["id"].startswith(("unisdr_", "nrcs_"))}
    assert set(new) == {"unisdr_terminology_2009_en", "unisdr_terminology_2009_ar", "nrcs_neh630_ch10"}
    for d in new.values():
        assert d["url"].startswith("https://") and d["licence"] and d["citation"] and d["language"] in ("en", "ar")
