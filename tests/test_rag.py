"""Step 7.1 (H8): tests for src/rag.py. Unit tests need no model; the retrieval test needs the built index."""
import importlib.util
import json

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
