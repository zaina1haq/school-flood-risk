"""Arabic school names: review list for the MoE 2015 schools whose Arabic-name field is in Latin letters.

Usage:  python scripts/school_names_review.py

The MoE/UNICEF 2015 source is NOT changed. For each school whose `name_ar` has no Arabic letters, the
nearest OSM education facility (amenity=school) with an Arabic name within 150 m is listed as an
UNOFFICIAL candidate, with the distance and how similar the English names are, so a person can confirm
it against an official list (education directorate). Output: results/school_names_review.csv.
"""
from __future__ import annotations

import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

import geopandas as gpd
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402

ARABIC = re.compile(r"[؀-ۿ]")
OSM_PATH = config.DATA_RAW / "schools" / "hotosm_pse_education_facilities_osm.gpkg"
MAX_DIST_M = 150.0
DROP = {"school", "schools", "for", "the", "of", "basic", "secondary", "secondrary", "sec", "elementary", "elemintary",
        "mixed", "co", "ed", "coed", "al", "el", "boys", "girls", "high", "upper", "lower", "primary"}
MIN_SIMILARITY = 0.75


def _tokens(name) -> str:
    t = re.sub(r"[^a-z ]", " ", str(name).lower().replace("-", " ").replace("_", " "))
    return " ".join(w for w in t.split() if w not in DROP)


def gender(name) -> str:
    t = str(name).lower()
    return "girls" if "girl" in t else "boys" if "boy" in t else ""


def similarity(a, b) -> float:
    a, b = _tokens(a), _tokens(b)
    return round(SequenceMatcher(None, a, b).ratio(), 2) if a and b else 0.0


def main() -> int:
    s = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer="schools")
    latin = s[~s["name_ar"].fillna("").str.contains(ARABIC)].copy()
    mixed = s[s["name_ar"].fillna("").str.contains(ARABIC) & s["name_ar"].fillna("").str.contains("[A-Za-z]")]
    osm = gpd.read_file(OSM_PATH).to_crs(config.CRS)
    osm = osm[(osm["amenity"] == "school") & osm["name_ar"].fillna("").str.contains(ARABIC)].copy()
    osm["geometry"] = osm.geometry.representative_point()
    near = gpd.sjoin(latin.assign(geometry=latin.buffer(MAX_DIST_M)), osm[["id", "name_ar", "name_en", "name", "geometry"]],
                     how="left", predicate="intersects", lsuffix="moe", rsuffix="osm")
    rows = []
    for sid, g in near.groupby("school_id", sort=True):
        src = latin[latin["school_id"] == sid].iloc[0]
        best = None
        for _, c in g[g["id"].notna()].iterrows():
            en = c["name_en_osm"] if isinstance(c["name_en_osm"], str) and c["name_en_osm"] else c["name_osm"]
            sim = similarity(src["name_en"], en)
            same_gender = gender(src["name_en"]) in ("", gender(en)) or gender(en) == ""
            dist = float(src.geometry.distance(osm.loc[osm["id"] == c["id"]].geometry.iloc[0]))
            if best is None or (sim, -dist) > (best[1], -best[3]):
                best = (c, sim, same_gender, dist, en)
        n_osm = int(g["id"].notna().sum())
        if best is None:
            rows.append({"school_id": sid, "source_id": src["source_id"], "name_ar_in_source": src["name_ar"],
                         "name_en_in_source": src["name_en"], "osm_candidate_name_ar": "", "osm_name_en": "", "osm_id": "",
                         "dist_m": None, "english_name_similarity": None, "osm_schools_within_150m": 0,
                         "status": "no OSM school with an Arabic name within 150 m"})
            continue
        c, sim, same_gender, dist, en = best
        ok = sim >= MIN_SIMILARITY and same_gender
        rows.append({"school_id": sid, "source_id": src["source_id"], "name_ar_in_source": src["name_ar"],
                     "name_en_in_source": src["name_en"], "osm_candidate_name_ar": c["name_ar_osm"] if ok else "",
                     "osm_name_en": en if ok else "", "osm_id": c["id"] if ok else "", "dist_m": round(dist, 1) if ok else None,
                     "english_name_similarity": sim, "osm_schools_within_150m": n_osm,
                     "status": "candidate: English names agree (unofficial OSM name, confirm before use)" if ok
                     else "no matching OSM name (nearby OSM schools have other names)"})
    out = pd.DataFrame(rows)
    out = out.sort_values("school_id")
    out.to_csv(config.RESULTS / "school_names_review.csv", index=False, encoding="utf-8-sig")
    print(f"schools with a Latin-letter Arabic name: {len(latin)} (all in directorate {sorted(latin['directorate'].unique())}); "
          f"mixed Arabic/Latin: {len(mixed)} ({', '.join(mixed['school_id'])})")
    print(out["status"].value_counts().to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
