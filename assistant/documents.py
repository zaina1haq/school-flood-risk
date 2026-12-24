"""Bilingual document search (approved 16 Dec): the user's Arabic question and a short technical English version.

Each version is one `search_documents` call. The two result lists are joined by rank (reciprocal rank fusion), because
the scores of two different queries are not comparable and must not be added. Duplicates are merged by chunk_id.
Lists of references are dropped: they contain the right words ("curve number") but support no statement.
The index and its thresholds (src/rag.py) are unchanged: a passage is used only if the server itself accepted it.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

from assistant.arabic import digits, plain

RRF_K = 60
PROJECT_DOCS = ("project_methodology", "project_team_decisions", "project_data_sources")
_NEG_AR, _NEG_EN = r"(?<!\w)(?:لا|ليس|ليست|لم|لن|بدون|غير|عدم|دون)(?!\w)", r"\b(?:not?|without|never|non|un\w+|lack\w*|absence|missing|no)\b"


# Project terms (normalised Arabic or English) -> the technical words the papers use. Search help only: it adds one more
# query to the fusion, and a passage still has to pass the server's own thresholds. It never contains an answer.
TERMS = [
    (r"رقم المنحن|curve number|scs|المنحنيات", "SCS-CN equation: runoff depth Q from rainfall P, initial abstraction Ia, potential maximum retention S"),
    (r"احتجاز|احتفاظ|امتصاص|retention", "potential maximum soil retention S and initial abstraction Ia"),
    (r"مؤشر خطر الفيضان|مؤشر الفيضان|fhi|flood hazard index", "Flood Hazard Index FHI weighted factors AHP map classes"),
    (r"مانع|حواجز|حاجز|تدعيم|تاهيل|retrofit", "retrofitting existing schools flood barriers elevation dry floodproofing wet floodproofing"),
    (r"اخلاء|طوارئ|خطه|اجراءات|سلامه|استعداد|تجهيز|وقايه|ارشادات|evacuat|emergency|preparedness", "school emergency plan evacuation flood preparedness"),
]


# One bilingual list of technical terms: (English in a passage, English term, Arabic term, Arabic in a question). It is used in both
# directions: the question's term goes into the English search (a free translation by the model often misses the technical term), and the passage's
# term gets its Arabic word. Words only: no definition, no judgement, no answer.
GLOSSARY = [
    (r"dry flood\s?proof", "dry floodproofing", "العزل الجاف", r"عزل\s+(?:ال)?جاف"),
    (r"wet flood\s?proof", "wet floodproofing", "العزل الرطب", r"(?:عزل|العزل)\s+(?:\w+\s+){0,3}(?:ال)?رطب|الجاف\s+وال\w*\s*رطب"),
    (r"retrofit", "retrofitting", "تحسين المبنى القائم", r"(?:تدعيم|تاهيل|تحسين)\s+(?:ال)?(?:مبني|مباني|مدرسه|مدارس)"),
    (r"freeboard", "freeboard", "الارتفاع الاحتياطي", r"ارتفاع\s+(?:ال)?احتياطي|freeboard"),
    (r"flood\s?plain", "floodplain", "السهل الفيضي", r"سه[لو]\w*\s+(?:ال)?فيضي"),
    (r"flood\s?way", "floodway", "مجرى الفيضان", r"مجري\s+(?:ال)?فيضان"),
    (r"flood\s?wall", "floodwall", "جدار الحماية من الفيضان", r"(?:جدار|جدران|حاجز|حواجز)\s+(?:\w+\s+){0,2}(?:ال)?فيضان"),
    (r"return period", "return period", "فترة الرجوع", r"فتره\s+(?:ال)?(?:رجوع|تكرار|عوده)"),
    (r"100-year|1-percent-annual", "1-percent-annual-chance flood (100-year flood)", "فيضان المئة سنة", r"فيضان\s+(?:ال)?(?:مئه|ميه|مايه|100)\s+(?:سنه|عام)"),
    (r"pairwise", "pairwise comparison", "المقارنة الزوجية", r"مقارنه\s+(?:ال)?زوجيه"),
    (r"consistency ratio", "consistency ratio", "نسبة الاتساق", r"نسبه\s+(?:ال)?اتساق"),
    (r"initial abstraction", "initial abstraction Ia", "الفاقد الأولي", r"(?:فاقد|فواقد|استخلاص)\s+(?:ال)?اولي"),
    (r"maximum (?:soil )?retention", "potential maximum soil retention S", "سعة الاحتفاظ القصوى للتربة", r"سعه\s+(?:ال)?(?:احتفاظ|احتجاز)"),
    (r"curve number", "curve number CN", "رقم المنحنى", r"رقم\s+(?:ال)?منحن"),
    (r"flood hazard index", "Flood Hazard Index", "مؤشر خطر الفيضان", r"مؤشر\s+(?:خطر\s+)?(?:ال)?فيضان"),
    (r"probability distribution", "probability distribution function, most suitable fit", "التوزيع الاحتمالي", r"توزيع\w*\s+(?:ال)?(?:احصائي|احتمالي)"),
    (r"flow accumulation", "flow accumulation", "تجمّع الجريان", r"(?:تجمع|تراكم)\s+(?:ال)?(?:جريان|تدفق)"),
    (r"surface runoff|overland flow", "surface runoff (overland flow)", "الجريان السطحي", r"جريان\s+(?:ال)?سطحي"),
    (r"channel runoff", "channel runoff", "جريان المجرى", r"جريان\s+(?:ال)?(?:مجري|مجاري|قناه|قنوات)"),
    (r"subsurface flow", "subsurface flow", "الجريان تحت السطحي", r"جريان\s+(?:ال)?(?:تحت|جوفي)"),
    (r"drainage density", "drainage density", "كثافة التصريف", r"كثافه\s+(?:ال)?تصريف"),
    (r"hydrologic soil group", "hydrologic soil group", "مجموعة التربة الهيدرولوجية", r"مجموع\w+\s+(?:ال)?تربه"),
    (r"antecedent", "antecedent moisture condition", "رطوبة التربة السابقة", r"رطوبه\s+(?:ال)?تربه"),
    (r"natural hazard", "hazard", "الخطر الطبيعي", r"(?:خطر|اخطار|مخاطر)\s+(?:ال)?طبيعي"),
    (r"\bexposure\b", "exposure", "التعرّض", r"(?<!\w)(?:و|ب|ل)?التعرض(?!\w)"),
    (r"vulnerabilit", "vulnerability", "الهشاشة", r"هشاشه|قابليه\s+(?:ال)?(?:تضرر|تاثر)"),
    (r"\brisk\b", "risk", "المخاطرة", r"(?<!\w)(?:و|ب|ل)?المخاطره?(?!\w)"),
    (r"resilien", "resilience", "القدرة على الصمود", r"صمود|المرونه"),
    (r"mitigation", "mitigation", "التخفيف", r"تخفيف"),
    (r"storm\s?water", "stormwater", "مياه الأمطار", r"مياه\s+(?:ال)?امطار"),
    (r"contingency plan", "contingency plan", "خطة الطوارئ", r"خطه\s+(?:ال)?(?:طوارئ|بديله)"),
    (r"stakeholders", "stakeholders", "الجهات المعنية", r"جهات\s+(?:ال)?معنيه"),
]
_DEFINITION = r"(?<!\w)(?:يعني|معني|معناه|تعريف|مفهوم|مصطلح|الفرق|فرق|definition|meaning|difference)(?!\w)"


def glossary(passages: list[dict]) -> dict:
    text = re.sub(r"\s+", " ", " ".join(p.get("passage") or "" for p in passages)).lower()
    return {en: ar for rx, en, ar, _ in GLOSSARY if re.search(rx, text)}


def question_terms(question: str) -> list[tuple[str, str]]:
    """(pattern in a passage, English term) of every technical term the question names."""
    q = plain(question)
    return [(rx, en) for rx, en, _, ar in GLOSSARY if re.search(ar, q) or re.search(rx, q)]


def asks_meaning(question: str) -> bool:
    return bool(re.search(_DEFINITION, plain(question)))


def term_query(question: str) -> str | None:
    """The question's technical terms in the words of the papers; a question about meaning asks for the definition."""
    terms = [en for _, en in question_terms(question)]
    return " ".join([*terms[:5], *(["definition"] if asks_meaning(question) else [])]) if terms else None


def term_queries(question: str) -> list[str]:
    """`term_query`, and for a question about meaning also the bare terms: in a short index the added word "definition" can outweigh the term itself."""
    q = term_query(question)
    return list(dict.fromkeys([q, q.removesuffix(" definition")])) if q else []


def technical_query(question: str) -> str | None:
    t = plain(question)
    hits = [en for rx, en in TERMS if re.search(rx, t)]
    return "; ".join(hits[:2]) or None


def is_reference_list(text: str) -> bool:
    """True for a bibliography page: many entries of the form 'Surname, A. ... (year)' for its length.

    Running text with citations, "(Shadeed 2010; Ponce and Hawkins 1996)", has years but no author initials."""
    t = text or ""
    initials = len(re.findall(r"\b[A-Z][\w'’-]+,\s+(?:[A-Z]\s?\.\s?-?)+", t))
    years = len(re.findall(r"\(\s*(?:19|20)\d\d[a-z]?\s*\)|[,.]\s*(?:19|20)\d\d[a-z]?\s*\.", t))
    words = max(1, len(t.split()))
    return initials >= 5 and years >= 3 and (initials + years) / words > 0.04


# "ISa = 02." for "Ia = 0.2 S": no number starts with 0 and another digit, so the PDF lost a decimal point and the symbols around it are not safe either.
_DAMAGED = re.compile(r"\b(?:[A-Z]\s)?[A-Za-z]\w{0,4}\s*=\s*0\d+\b\.?(?!\d)")
DAMAGED = "(equation not readable in the PDF text)"


def usable_text(text: str) -> str | None:
    """The passage without its reference list and without equations whose decimal point was lost; None when nothing but references is left."""
    text = _DAMAGED.sub(DAMAGED, text or "")
    if not is_reference_list(text):
        return text
    m = re.search(r"\bReferences?\b|\bREFERENCES?\b", text)
    head = text[:m.start()].strip() if m else ""
    return head if len(head.split()) >= 60 and not is_reference_list(head) else None


def english_query_problem(question: str, query_en: str) -> str | None:
    """Why the English version may not be used: it lost a number or a negation of the question."""
    nums = set(re.findall(r"\d+(?:\.\d+)?", digits(question)))
    missing = nums - set(re.findall(r"\d+(?:\.\d+)?", digits(query_en)))
    if missing:
        return f"numbers lost: {sorted(missing)}"
    if re.search(_NEG_AR, plain(question)) and not re.search(_NEG_EN, query_en.lower()):
        return "negation lost"
    return None


def _order_of(result: dict, usable: dict) -> list[str]:
    if not result or not result.get("ok"):
        return []
    return [t["chunk_id"] for t in result["technical"].get("passages") or [] if t.get("chunk_id") in usable]


_ASKS_EQUATION = re.compile(r"(?<!\w)(?:و|ب|ال|بال|لل)?(?:معادل\w*|قانون|صيغه)(?!\w)|\b(?:equation|formula)s?\b")
_READABLE = re.compile(r"\b[A-Z][A-Za-z]{0,2}\s*=\s*[(\[][^()\[\]=]*[A-Za-z][^()\[\]=]*[-−–+*/][^()\[\]=]*[)\]]")


def asks_equation(question: str) -> bool:
    return bool(_ASKS_EQUATION.search(plain(question)))


def has_equation(text: str) -> bool:
    """An equation whose brackets survived the PDF: "Q = (P − 0.2S)2 ...", not "CN S= + 1000 10"."""
    return bool(_READABLE.search(re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or ""))))


def fuse(results: list[dict], k: int = 5, weights: list[float] | None = None, equation: bool = False) -> tuple[list[dict], dict]:
    """(best passages, report) from several `search_documents` payloads.

    `equation`: the question asks for one, so the two best passages that contain a readable equation stay among the `k`."""
    score, best, found, dropped = {}, {}, {}, []
    for i, r in enumerate(results):
        if not r or not r.get("ok"):
            continue
        tech = r["technical"].get("passages") or []
        for rank, (p, t) in enumerate(zip(r["simple"].get("passages") or [], tech), start=1):
            cid = t.get("chunk_id") or f"{p.get('cite')}|{(p.get('passage') or '')[:40]}"
            text = usable_text(p.get("passage") or "")
            if text is None:
                if cid not in dropped:
                    dropped.append(cid)
                continue
            score[cid] = score.get(cid, 0.0) + (weights[i] if weights else 1.0) / (RRF_K + rank)
            found.setdefault(cid, []).append(i)
            best.setdefault(cid, {**p, "passage": text, "chunk_id": cid, "doc_id": t.get("doc_id"),
                                  "source_type": "project document" if t.get("doc_id") in PROJECT_DOCS else "published source"})
    ranked = sorted(score, key=lambda c: -score[c])
    first = [next((c for c in _order_of(r, best)), None) for r in results]           # the best passage of every query stays
    keep = {c for c in first if c}
    if equation:
        keep |= set([c for c in ranked if has_equation(best[c]["passage"])][:2])
    order = sorted(keep, key=ranked.index) + [c for c in ranked if c not in keep]
    order = order[:max(k, len(keep))]
    return [best[c] for c in order], {"candidates": len(score), "reference_lists_dropped": dropped,
                                      "fusion": f"reciprocal rank, k = {RRF_K}", "found_by_query": {c: found[c] for c in order}}


_STOP = set("the a an of to in for and or is are was were be what how which with on by from this that it its as at do does should have has than".split())
# Sentences in which a source judges or limits something. Cutting them out of an excerpt can turn its meaning around.
JUDGES = re.compile(r"(?i)\b(?:poor choice|not (?:be )?(?:recommended|allowed|permitted|appropriate|acceptable|suitable|considered)|unsuitable|inappropriate|"
                    r"(?:should|must|may|can) (?:not|never)|never|only (?:if|when|where|in|under)|limited (?:to|circumstances)|as a general rule|"
                    r"(?:most|more) (?:suitable|appropriate|effective)|best|recommended|preferred|acceptable|significant concern|in conclusion|concluded)\b")


def sentences(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text or "")                      # formulas of the PDFs use mathematical letters
    t = re.sub(r"\s+", " ", re.sub(r"ـ{3,}", " ", t)).strip()
    # not after "J.", "Vol.", "et al." or "1.", and not after a colon: a list belongs to the sentence that opens it
    return [p for p in re.split(r"(?<![\s(][A-Za-z]\.)(?<!Sc\.)(?<!Res\.)(?<!Vol\.)(?<!\bal\.)(?<!\s\d\.)(?<!Dr\.)(?<!No\.)(?<=[.!?؟;])\s+", t) if p]


def _stem(w: str) -> str:
    return re.sub(r"(?:ing|ed|es|s)$", "", w)[:7] if re.match(r"[a-z]", w) else w


_REFERS = re.compile(r"(?:This|These|It|They|Such|Its|Their)\b|(?:و|ف)?(?:هذا|هذه|هؤلاء)\s")


def subject_at(parts: list[str], k: int) -> int:
    """Index of the sentence that names what sentence `k` speaks about: "This type of runoff is negligible" says nothing without it."""
    at = k
    while at and k - at < 4 and _REFERS.match(parts[at]):
        at -= 1
    return at


def snippet(text: str, queries: list[str], size: int = 900) -> str:
    """The sentences of a long passage (about `size` characters, in their order) that speak about the queries.

    Each sentence counts the different query words in it, so a table that repeats one word does not win; a sentence that
    judges or limits the subject counts extra, because leaving it out could reverse what the source says."""
    parts = sentences(text)
    if sum(len(p) + 1 for p in parts) <= size:
        return " ".join(parts)
    terms = {_stem(w) for q in queries for w in re.findall(r"[\w-]{3,}", plain(q)) if w not in _STOP}
    symbols = {x for q in queries for x in re.findall(r"(?<![A-Za-z])[A-Z][a-z]?(?![A-Za-z])", q)}           # "Ia" and "S" of the question's terms
    relation = re.compile(r"(?<![A-Za-z])(?:" + "|".join(r"\s?".join(x) for x in sorted(symbols)) + r")\s*=\s*[^=]{0,20}\d") if symbols else None
    common = {w: sum(w in {_stem(x) for x in re.findall(r"[\w-]{3,}", plain(p))} for p in parts) for w in terms}
    score = []
    for p in parts:
        words = {_stem(x) for x in re.findall(r"[\w-]{3,}", plain(p))}
        hits = sum(1.0 / (1 + 0.15 * common[w]) for w in terms & words)
        score.append(hits * (1.6 if JUDGES.search(p) else 1.0) + (1.0 if "=" in p else 0.0) + (1.5 if relation and relation.search(p) else 0.0) - (0.5 if len(re.findall(r"\d", p)) > 0.25 * len(p) else 0))
        score[-1] *= 1.5 / (1 + len(p) / 300)                            # a table or diagram without full stops collects words by its length
        if len(re.findall(r"[,،;]", p)) >= 5 and re.search(r"\b(?:are|include|includes|namely)\b", p):
            score[-1] += 1.0                                            # a sentence that lists things answers "which" and "how many"
    near = [score[i] + 0.3 * max(score[i - 1] if i else 0, score[i + 1] if i + 1 < len(parts) else 0) for i in range(len(parts))]
    keep, used = set(), 0
    for i in sorted(range(len(parts)), key=lambda i: (-near[i], i)):
        group = [j for j in range(subject_at(parts, i), i + 1) if j not in keep]        # never "This ..." without what it speaks about
        n = sum(min(len(parts[j]), 450) + 1 for j in group)
        if used + n > size and keep:
            continue
        keep.update(group)
        used += n
    out, last = [], -1
    for i in sorted(keep):
        if i != last + 1:
            out.append("…")
        out.append(parts[i] if len(parts[i]) <= 450 else parts[i][:450] + " …")
        last = i
    return " ".join(out) + (" …" if last < len(parts) - 1 else "")


def verbatim(quote: str, text: str) -> str | None:
    """The quoted words as they stand in the passage, or None when they are not there. Spaces and hyphens lost in a PDF are ignored."""
    quote = re.sub(r"^\W*(?:passage\W*)?(?:\[?\d{1,2}\]?\W+)?", "", quote.strip(), flags=re.I) if re.match(r"\W*(?:passage|\[\d)", quote.strip(), re.I) else quote
    t = " ".join(sentences(text))
    place, letters = [], []
    for i, c in enumerate(t):
        for x in plain(c):
            if x.isalnum():
                letters.append(x)
                place.append(i)
    flat, found = "".join(letters), []
    for piece in re.split(r"\.{3}|…", quote):
        key = "".join(x for x in plain(piece) if x.isalnum())
        if len(key) < 6:
            continue
        at = flat.find(key)
        if at < 0 and len(key) > 30:                                   # a small copying error: the longest common part must be most of it
            m = difflib.SequenceMatcher(None, flat, key, autojunk=False).find_longest_match()
            at, key = (m.a, flat[m.a:m.a + m.size]) if m.size >= 0.6 * len(key) else (-1, key)
        if at < 0:
            return None
        a, b = place[at], place[at + len(key) - 1] + 1
        while a and t[a - 1].isalnum():
            a -= 1
        while b < len(t) and t[b].isalnum():
            b += 1
        found.append(t[a:b].strip())
    return " … ".join(found) or None
