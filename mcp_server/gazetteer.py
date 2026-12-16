"""Local place search for `search_places` (MCP Part A, step A2). No online geocoder.

The gazetteer file (`config.GAZETTEER_PATH`) is built by `scripts/build_gazetteer.py` from four
local sources: COD-AB governorates (polygons), MoE schools 2015 (points), MoE locality names and
PCBS codes (taken from the school list), and GeoNames populated places (points, CC BY 4.0).

How a name is matched (in this order; the first tiers are the most certain):
1. exact      the normalised query equals a normalised name or alias of the place;
2. variant    same consonant "skeleton" of a Latin transliteration (Bayta / Beita / Beitaa);
3. prefix     a name starts with the query (for autocomplete as the user types);
4. word       the query is a whole word inside a name ("Furik" -> "Beit Furik");
5. fuzzy      difflib similarity >= FUZZY_CUTOFF (spelling mistakes).
Only an `exact` match can resolve a place on its own, and only when exactly one place matches.
"exact" means equal AFTER normalisation (below); there is no separate raw-text tier.

Counts (finding F09, 15 Dec): `search` reports n_exact, n_variant (same transliteration skeleton),
n_approximate (prefix, word, fuzzy), n_candidates (all), n_displayed and `truncated` (True only
when candidates of the DISPLAYED kind were cut by the limit). When a place is resolved or
ambiguous, only the exact matches are displayed: the hidden variant / approximate candidates are
counted in n_not_displayed_lower_quality, never presented as "more results".
Each match carries `match_quality`: exact | variant | approximate.
Everything else is returned as candidates that the user must confirm (approved rule:
"Do not automatically accept uncertain matches").

Normalisation (both the query and the names, so the two sides always agree):
- Unicode NFKD; combining marks removed: Arabic tashkeel, hamza and madda on alef/waw/ya, Latin
  accents (ā -> a);
- Arabic: tatweel removed, ة -> ه, ى -> ي, Arabic-Indic digits -> 0-9;
- lower case; apostrophes and ‘ ’ ` ʿ ʾ removed; - _ . , ( ) / -> space;
- the article (ال at the start of an Arabic word; al, el, ad, ar, as, at, ash, az, an, adh as
  separate Latin words) is dropped, so "Al-Khalil", "Khalil" and "الخليل" -> "خليل"/"khalil";
- a few school-name abbreviations of the MoE list are expanded (sec. -> secondary).
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from src import config

FUZZY_CUTOFF = 0.80          # difflib ratio; fuzzy hits are only suggestions, never auto-accepted
MIN_PREFIX_LEN = 2
MIN_FUZZY_LEN = 4
MIN_SKELETON_LEN = 3

# Default ranking (approved: "prioritise Palestinian localities and schools"). Lower = earlier.
KIND_RANK = {"governorate": 0, "locality": 1, "refugee_camp": 1, "university": 1, "landmark": 1, "school": 2,
             "populated_place": 3}
FCODE_LAST = {"STLMT"}       # GeoNames "israeli settlement": kept, shown after other places
TIER_RANK = {"exact": 0, "variant": 1, "prefix": 2, "word": 3, "fuzzy": 4}
TIER_SCORE = {"exact": 1.0, "variant": 0.9, "prefix": 0.8, "word": 0.7}

_AR_MAP = str.maketrans({"ة": "ه", "ى": "ي", "ـ": "",
                         **{chr(0x0660 + i): str(i) for i in range(10)},
                         **{chr(0x06F0 + i): str(i) for i in range(10)}})
_DROP = re.compile(r"['’‘`ʿʾ´]")
_SPACE = re.compile(r"[\s\-_.,;:()\[\]/\\\"«»]+")
_LATIN_ARTICLES = {"al", "el", "ad", "ar", "as", "at", "ash", "az", "an", "adh", "ed", "es", "et", "ez"}
_ABBREV = {"sec": "secondary", "secondry": "secondary", "elem": "elementary", "prim": "primary",
           "sch": "school", "bas": "basic"}


def normalize(text) -> str:
    """Normal form used for matching (see module docstring). Empty input -> ''."""
    if text is None or (isinstance(text, float) and text != text):
        return ""
    s = unicodedata.normalize("NFKD", str(text))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.translate(_AR_MAP).lower()
    s = _DROP.sub("", s)
    words = [w for w in _SPACE.split(s) if w]
    out = []
    for w in words:
        if w.startswith("ال") and len(w) > 3:
            w = w[2:]
        elif w.startswith("وال") and len(w) > 4:      # "رام الله والبيرة"
            w = "و" + w[3:]
        if w in _LATIN_ARTICLES and len(words) > 1:
            continue
        out.append(_ABBREV.get(w, w))
    return " ".join(out)


_SKEL = [("kh", "x"), ("sh", "$"), ("gh", "g"), ("th", "t"), ("dh", "d"), ("ph", "f"),
         ("q", "k"), ("c", "k")]


def skeleton(norm: str) -> str:
    """Consonant skeleton of a normalised LATIN name (vowels, y, w, h dropped); '' for Arabic."""
    if not norm or not norm.isascii():
        return ""
    s = norm.replace(" ", "")
    for a, b in _SKEL:
        s = s.replace(a, b)
    s = re.sub(r"[aeiouyhw]", "", s)
    s = re.sub(r"(.)\1+", r"\1", s)
    return s if len(s) >= MIN_SKELETON_LEN else ""


# ---------------------------------------------------------------------------------------
class GazetteerMissing(Exception):
    pass


@dataclass
class Index:
    places: pd.DataFrame                 # one row per place (index = place_id)
    keys: dict                           # normalised name -> set(place_id)
    skeletons: dict                      # skeleton -> set(place_id)
    meta: dict                           # build report (sources, dates, counts)


def _names(row) -> list[str]:
    names = [row.get("name_ar"), row.get("name_en")]
    try:
        names += json.loads(row.get("aliases") or "[]")
    except ValueError:
        pass
    return [n for n in names if isinstance(n, str) and n.strip()]


def build_index(places: pd.DataFrame, meta: dict | None = None) -> Index:
    keys, skels = {}, {}
    for pid, row in places.iterrows():
        for n in _names(row):
            k = normalize(n)
            if not k:
                continue
            keys.setdefault(k, set()).add(pid)
            sk = skeleton(k)
            if sk:
                skels.setdefault(sk, set()).add(pid)
    return Index(places, keys, skels, meta or {})


@lru_cache(maxsize=2)
def _load(path_str: str, mtime: float) -> Index:
    p = Path(path_str)
    df = pd.read_csv(p, dtype={"pcbs_code": str, "source_id": str, "adm2_pcode": str, "fcode": str},
                     keep_default_na=False, na_values={"lat": [""], "lon": [""], "x": [""], "y": [""],
                                                      "link_distance_m": [""]})
    for c in ("in_study_area", "in_nablus_governorate", "hidden"):
        if c in df:
            df[c] = df[c].map({"True": True, "False": False, True: True, False: False}).astype(object)
            df.loc[~df[c].isin([True, False]), c] = None
    meta_p = p.with_suffix(".json")
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    return build_index(df.set_index("place_id", drop=False), meta)


def load_index(path=None) -> Index:
    p = Path(path or config.GAZETTEER_PATH)
    if not p.exists():
        from mcp_server.responses import public_path
        raise GazetteerMissing(f"gazetteer not built: {public_path(p)} (run scripts/build_gazetteer.py)")
    return _load(str(p), p.stat().st_mtime)


# ---------------------------------------------------------------------------------------
def _true(v) -> bool:
    """True for True / numpy True only (None, NaN and "" are not True)."""
    try:
        return bool(v == True) and not isinstance(v, str)  # noqa: E712
    except (TypeError, ValueError):
        return False


def _rank_key(place: pd.Series, tier: str, score: float):
    kind_rank = KIND_RANK.get(place["kind"], 9) + (1 if place.get("fcode") in FCODE_LAST else 0)
    in_area = 0 if _true(place.get("in_study_area")) else 1
    return (TIER_RANK[tier], -round(score, 3), kind_rank, in_area, str(place.get("name_en") or ""))


MATCH_QUALITY = {"exact": "exact", "variant": "variant", "prefix": "approximate", "word": "approximate",
                 "fuzzy": "approximate"}


def search(index: Index, query: str, kinds=None, adm2_pcode=None, limit: int = 10,
           prefix_only: bool = False, include_hidden: bool = False) -> dict:
    """Find places. Returns {"query_normalized", "resolution", "matches": [...], "n_total", "counts"}.

    n_total (kept for compatibility) = counts["n_candidates"]; see the module docstring (F09).

    resolution: "resolved" (exactly one exact match), "ambiguous" (several exact matches),
    "needs_confirmation" (only non-exact matches), "suggestions" (prefix_only mode),
    "not_found".
    """
    q = normalize(query)
    hits: dict[str, tuple[str, float, str]] = {}      # place_id -> (tier, score, matched key)

    def add(pid, tier, score, key):
        old = hits.get(pid)
        if old is None or (TIER_RANK[tier], -score) < (TIER_RANK[old[0]], -old[1]):
            hits[pid] = (tier, score, key)

    if q:
        if not prefix_only:
            for pid in index.keys.get(q, ()):
                add(pid, "exact", 1.0, q)
            sk = skeleton(q)
            for pid in index.skeletons.get(sk, ()) if sk else ():
                add(pid, "variant", TIER_SCORE["variant"], q)
        if len(q) >= MIN_PREFIX_LEN:
            for k, pids in index.keys.items():
                if k.startswith(q) and k != q:
                    for pid in pids:
                        add(pid, "prefix", TIER_SCORE["prefix"], k)
                elif not prefix_only and len(q) >= 3 and f" {q} " in f" {k} " and k != q:
                    for pid in pids:
                        add(pid, "word", TIER_SCORE["word"], k)
        if not prefix_only and len(q) >= MIN_FUZZY_LEN:
            for k in difflib.get_close_matches(q, index.keys.keys(), n=25, cutoff=FUZZY_CUTOFF):
                r = difflib.SequenceMatcher(None, q, k).ratio()
                for pid in index.keys[k]:
                    add(pid, "fuzzy", round(0.6 * r, 3), k)

    P = index.places
    rows = []
    for pid, (tier, score, key) in hits.items():
        place = P.loc[pid]
        if _true(place.get("hidden")) and not include_hidden:
            continue
        if kinds and place["kind"] not in kinds:
            continue
        if adm2_pcode and place.get("adm2_pcode") != adm2_pcode:
            continue
        rows.append((_rank_key(place, tier, score), pid, tier, score, key))
    rows.sort()
    exact = [r for r in rows if r[2] == "exact"]
    if prefix_only:
        resolution = "suggestions" if rows else "not_found"
    elif len(exact) == 1:
        resolution = "resolved"
    elif len(exact) > 1:
        resolution = "ambiguous"
    elif rows:
        resolution = "needs_confirmation"
    else:
        resolution = "not_found"
    pool = exact if resolution in ("resolved", "ambiguous") and len(exact) <= limit else rows
    shown = pool[:limit]
    matches = [{"place_id": pid, "match_type": tier, "match_quality": MATCH_QUALITY[tier], "score": score,
                "matched_name": key} for _, pid, tier, score, key in shown]
    n_by = {qual: sum(1 for r in rows if MATCH_QUALITY[r[2]] == qual) for qual in ("exact", "variant", "approximate")}
    counts = {"n_exact": n_by["exact"], "n_variant": n_by["variant"], "n_approximate": n_by["approximate"],
              "n_candidates": len(rows), "n_displayed": len(shown), "truncated": len(pool) > len(shown),
              "n_not_displayed_lower_quality": len(rows) - len(pool),
              "displayed_scope": ("exact matches only" if pool is exact and resolution in ("resolved", "ambiguous")
                                  else "all candidates, best first")}
    return {"query_normalized": q, "resolution": resolution, "matches": matches, "n_total": len(rows),
            "counts": counts}


def get_place(index: Index, place_id: str):
    """The gazetteer row of `place_id`, or None."""
    try:
        return index.places.loc[place_id]
    except KeyError:
        return None
