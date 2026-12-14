"""PCBS indicators by indicator, geography and period (Step 6.1, H7; brief M5).

Data: data/processed/pcbs/pcbs_indicators.csv and crosswalk_geography.csv, built by
scripts/import_pcbs.py. Every value is kept at the geography and period PCBS published it for:
nothing is divided, summed or moved to another geography here.

`indicator(name, geography, period=None)` always returns a dict with a `status`:
- "ok"                        value, unit, period, data type, source title + link, access date, note
- "not_available_in_source"   the PCBS table has ".." for that cell
- "unknown_indicator"         `available` lists the indicators
- "unknown_geography"         nothing in the crosswalk has that code or name
- "ambiguous_geography"       the name fits several geographies (e.g. "نابلس" = governorate and city): `candidates`
- "incompatible_geography"    a drawn area / point / buffer, or a level PCBS does not publish this indicator for:
                              `published_levels`, and `parent` when the governorate of a locality is known
- "unavailable_period"        `available_periods`

Geographies are found by PCBS code (governorate "1115", locality "11151215"), "PS" / "WB" / "GS",
COD-AB code ("PSE.001.004" or "PS0115"), MoE locality code ("151215"), or name in Arabic or English.
"""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config

REGIONS = {"PS": ("country", "فلسطين", "Palestine"), "WB": ("region", "الضفة الغربية", "West Bank"),
           "GS": ("region", "قطاع غزة", "Gaza Strip")}
SHAPE_TYPES = {"polygon", "multipolygon", "point", "buffer", "bbox", "drawn_area", "feature", "featurecollection"}
LEVEL_AR = {"country": "الدولة", "region": "المنطقة", "governorate": "المحافظة", "locality": "التجمع السكاني"}


@lru_cache(maxsize=1)
def load_indicators(path=None) -> pd.DataFrame:
    return pd.read_csv(path or config.PCBS_INDICATORS_PATH, dtype={"geography_code": str, "period": str},
                       encoding="utf-8-sig", keep_default_na=False, na_values=[""])


@lru_cache(maxsize=1)
def load_crosswalk(path=None) -> pd.DataFrame:
    return pd.read_csv(path or config.PCBS_CROSSWALK_PATH, dtype=str, encoding="utf-8-sig",
                       keep_default_na=False)


def _norm(text) -> str:
    """Compare names: lower case, no '*', no Arabic diacritics, unified alef / ta marbuta / ya, single spaces."""
    t = str(text).strip().lower().replace("*", "")
    t = re.sub(r"[ً-ْٰـ]", "", t)               # harakat, superscript alef, tatweel
    t = re.sub("[إأآ]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", t)


def list_indicators(table: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per indicator: labels, unit, data type, published levels, periods, source."""
    t = load_indicators() if table is None else table
    g = t.groupby("indicator")
    return pd.DataFrame({
        "label_en": g["indicator_label_en"].first(), "label_ar": g["indicator_label_ar"].first(),
        "unit": g["unit"].first(), "data_type": g["data_type"].first(),
        "levels": g["geography_level"].agg(lambda s: sorted(set(s))),
        "periods": g["period"].agg(lambda s: sorted(set(s))),
        "source_title": g["source_title"].first(), "source_url": g["source_url"].first(),
    }).reset_index()


def resolve_geography(geography, crosswalk: pd.DataFrame | None = None) -> list[dict]:
    """All geographies matching a code or name: [{level, code, name_ar, name_en, parent_code, codab_pcode}]."""
    cw = load_crosswalk() if crosswalk is None else crosswalk
    g = str(geography).strip()
    found = []
    if g.upper() in REGIONS:
        lvl, ar, en = REGIONS[g.upper()]
        return [{"level": lvl, "code": g.upper(), "name_ar": ar, "name_en": en, "parent_code": "", "codab_pcode": ""}]
    key = _norm(g)
    for code, (lvl, ar, en) in REGIONS.items():
        if key in (_norm(ar), _norm(en)):
            found.append({"level": lvl, "code": code, "name_ar": ar, "name_en": en, "parent_code": "", "codab_pcode": ""})
    hits = cw[(cw["pcbs_code"] == g) | (cw["codab_pcode"].str.upper() == g.upper()) & (cw["geography_level"] == "governorate")
              | (cw["codab_srcid"].str.upper() == g.upper()) & (cw["geography_level"] == "governorate")
              | (cw["moe_locid"] == g.lstrip("0")) & (cw["moe_locid"] != "")]
    if hits.empty:
        names = cw["pcbs_name_ar"].map(_norm), cw["pcbs_name_en"].map(_norm), cw["codab_name"].map(_norm)
        mask = (names[0] == key) | (names[1] == key) | ((names[2] == key) & (cw["geography_level"] == "governorate"))
        mask |= cw["moe_locname"].fillna("").map(lambda s: key in {_norm(n) for n in s.split("|") if n.strip()})
        hits = cw[mask]
    for r in hits.drop_duplicates("pcbs_code").itertuples():
        found.append({"level": r.geography_level, "code": r.pcbs_code, "name_ar": r.pcbs_name_ar,
                      "name_en": r.pcbs_name_en, "parent_code": r.parent_code, "codab_pcode": r.codab_pcode})
    return found


def _is_shape(geography) -> bool:
    if isinstance(geography, dict):
        return str(geography.get("type", "")).lower() in SHAPE_TYPES or "coordinates" in geography or "geometry" in geography
    return hasattr(geography, "geom_type") or hasattr(geography, "__geo_interface__")


def indicator(name: str, geography, period: str | None = None,
              table: pd.DataFrame | None = None, crosswalk: pd.DataFrame | None = None) -> dict:
    """Value of PCBS indicator `name` for `geography` and `period` (latest published if None). See module doc."""
    t = load_indicators() if table is None else table
    cw = load_crosswalk() if crosswalk is None else crosswalk
    rows = t[t["indicator"] == name]
    if rows.empty:
        return {"status": "unknown_indicator", "indicator": name, "available": sorted(t["indicator"].unique())}
    levels = sorted(set(rows["geography_level"]))
    if _is_shape(geography):
        return {"status": "incompatible_geography", "indicator": name, "published_levels": levels,
                "message_en": f"PCBS publishes this indicator only for: {', '.join(levels)}. "
                              "A drawn area, point or buffer is not a PCBS geography; use the locality or governorate that contains it.",
                "message_ar": "ينشر الجهاز المركزي للإحصاء هذا المؤشر على مستوى: "
                              + "، ".join(LEVEL_AR[x] for x in levels)
                              + ". المنطقة المرسومة ليست وحدة إحصائية؛ استخدم التجمع أو المحافظة التي تقع فيها."}
    cands = resolve_geography(geography, cw)
    if not cands:
        return {"status": "unknown_geography", "indicator": name, "geography": str(geography)}
    usable = [c for c in cands if c["level"] in levels]
    if len(usable) > 1:
        return {"status": "ambiguous_geography", "indicator": name, "candidates": usable}
    if not usable:
        c = cands[0] if len(cands) == 1 else None
        out = {"status": "incompatible_geography", "indicator": name, "published_levels": levels,
               "geography": cands if c is None else c,
               "message_en": f"PCBS publishes this indicator for {', '.join(levels)}, not for "
                             f"{', '.join(sorted({x['level'] for x in cands}))}. Values are never divided or moved between geographies."}
        if c is not None and c["level"] == "locality" and "governorate" in levels:
            p = cw[(cw["pcbs_code"] == c["parent_code"]) & (cw["geography_level"] == "governorate")]
            if len(p):
                out["parent"] = {"level": "governorate", "code": c["parent_code"], "name_ar": p.iloc[0]["pcbs_name_ar"],
                                 "name_en": p.iloc[0]["pcbs_name_en"]}
        return out
    geo = usable[0]
    sel = rows[(rows["geography_code"] == geo["code"]) & (rows["geography_level"] == geo["level"])]
    if sel.empty:
        return {"status": "unavailable_period", "indicator": name, "geography": geo, "available_periods": [],
                "message_en": "PCBS published no value of this indicator for this geography."}
    periods = sorted(sel["period"].unique())
    later_missing = []
    if period is None:
        published = sel[sel["value"].notna()]
        r = published.sort_values("period").iloc[-1] if len(published) else sel.sort_values("period").iloc[-1]
        later_missing = sorted(sel[(sel["period"] > r["period"]) & sel["value"].isna()]["period"])
    else:
        p = str(period).strip().replace("-", "/")
        match = sel[sel["period"] == p]
        if match.empty and "/" not in p:          # "2024" -> the scholastic year that starts in 2024
            match = sel[sel["period"].str.startswith(p + "/")]
        if match.empty:
            return {"status": "unavailable_period", "indicator": name, "geography": geo, "available_periods": periods}
        r = match.iloc[0]
    out = {"status": "ok", "indicator": name, "label_en": r["indicator_label_en"], "label_ar": r["indicator_label_ar"],
           "geography_level": r["geography_level"], "geography_code": r["geography_code"],
           "geography_name_ar": r["geography_name_ar"], "geography_name_en": r["geography_name_en"],
           "codab_pcode": geo["codab_pcode"], "period": r["period"],
           "value": None if pd.isna(r["value"]) else float(r["value"]), "unit": r["unit"],
           "data_type": r["data_type"], "source_title": r["source_title"], "source_url": r["source_url"],
           "accessed": r["accessed"], "note": "" if pd.isna(r["note"]) else r["note"], "available_periods": periods}
    if later_missing:
        out["note"] = (out["note"] + "; " if out["note"] else "") + \
            f"latest published value; {', '.join(later_missing)}: '..' (not available) in the PCBS table"
    if out["value"] is None:
        out["status"] = "not_available_in_source"
    return out


@lru_cache(maxsize=1)
def _school_locality(path=None) -> pd.DataFrame:
    return pd.read_csv(path or config.PCBS_SCHOOL_LOCALITY_PATH, dtype=str, encoding="utf-8-sig", keep_default_na=False)


def school_locality(school_id: str) -> dict:
    """PCBS locality of one of the 323 schools (point in the PCBS locality polygon; method says how it was checked)."""
    s = _school_locality()
    r = s[s["school_id"] == school_id]
    if r.empty:
        return {"status": "unknown_school", "school_id": school_id}
    r = r.iloc[0]
    return {"status": "ok", "school_id": school_id, "loc_code": r["pcbs_loc_code"], "name_ar": r["pcbs_name_ar"],
            "name_en": r["pcbs_name_en"], "method": r["method"], "moe_locid": r["moe_locid"]}
