"""Build the PCBS indicator table and the geography crosswalk (Step 6.1, H7).

Usage:  python scripts/import_pcbs.py        (after scripts/download_pcbs_hub.py)

Inputs (data/raw/, not in Git):
- pcbs/pcbs_schools_2011-2024.xlsx       PCBS: schools by supervising authority, region, governorate
- pcbs/hub/*.json|geojson + manifest.json PCBS hub: locality polygons, 2017 census, 2017-2026 estimates
- boundaries/pse_admin2.shp              OCHA COD-AB governorates (codes adm2_pcode, adm2_srcid)
- schools_moe2015/schools_WB.shp         MoE/UNICEF 2015 schools (locality code locid, name locname)
- processed/schools_primary_moe2015.gpkg the 323 Nablus schools (Step 1.4)

Outputs (data/processed/pcbs/):
- pcbs_indicators.csv          long table: one value per indicator, geography and period, with its source
- crosswalk_geography.csv      PCBS governorate and locality codes <-> COD-AB codes <-> MoE locality codes
- localities_pcbs.gpkg         PCBS locality polygons with a PCBS code (layer "localities", EPSG:28191)
- localities_pcbs_gazetteer.csv one row per locality: code, names, governorate, centroid (EPSG:28191 + lon/lat)
- school_locality_nablus.csv   each of the 323 schools -> PCBS locality (polygon), checked against MoE locid
- moe_localities_westbank.csv  every MoE 2015 locality (code + name) in the West Bank -> PCBS locality

Rules: values are stored at their published geography and period, never divided or summed by us.
".." in a PCBS table = not available (row kept, value empty); "-" = nil (0).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config  # noqa: E402  (import src first: PROJ paths)

RAW = config.DATA_RAW
HUB = RAW / "pcbs" / "hub"
OUT = config.DATA_PROCESSED / "pcbs"

SCHOOLS_XLSX = RAW / "pcbs" / "pcbs_schools_2011-2024.xlsx"
SCHOOLS_SOURCE = {
    "source_title": "PCBS: Distribution of Schools in Palestine by Supervising Authority, Region and Governorate, "
                    "Scholastic Years 2011/2012-2024/2025 (source inside the table: MoEHE, education survey database, 2025)",
    "source_url": "https://www.pcbs.gov.ps/Portals/_Rainbow/Documents/Schools_en.html",
    "accessed": "2026-12-11",
}
AUTHORITY = {"All authorities": "all_authorities", "Government": "government", "UNRWA": "unrwa", "Private": "private"}
AUTHORITY_AR = {"all_authorities": "كافة الجهات", "government": "حكومة", "unrwa": "وكالة الغوث", "private": "خاصة"}

# PCBS governorate names (schools table) -> COD-AB adm2_name. Reviewed by hand on 14 Dec 2026; the codes are
# then checked: the last two digits of COD-AB adm2_srcid and of the PCBS hub GOVCODE are the same PCBS code.
GOV_NAME_TO_CODAB = {
    "Jenin": "Jenin", "Tubas & Northern Valleys": "Tubas", "Tulkarm": "Tulkarm", "Nablus": "Nablus",
    "Qalqiliya": "Qalqilya", "Salfit": "Salfit", "Ramallah & Al-Bireh": "Ramallah", "Jericho & Al Aghwar": "Jericho",
    "Jerusalem": "Jerusalem", "Bethlehem": "Bethlehem", "Hebron": "Hebron", "North Gaza": "North Gaza",
    "Gaza": "Gaza", "Dier al Balah": "Deir Al-Balah", "Khan Yunis": "Khan Younis", "Rafah": "Rafah",
}
REGIONS = {"Palestine": ("country", "PS", "فلسطين"), "West Bank": ("region", "WB", "الضفة الغربية"),
           "Gaza Strip": ("region", "GS", "قطاع غزة")}
COLUMNS = ["indicator", "indicator_label_en", "indicator_label_ar", "geography_level", "geography_code",
           "geography_name_ar", "geography_name_en", "period", "value", "unit", "data_type",
           "source_title", "source_url", "accessed", "note"]


def _hub_manifest() -> dict:
    return json.loads((HUB / "manifest.json").read_text(encoding="utf-8"))


def _hub_table(name: str) -> pd.DataFrame:
    j = json.loads((HUB / f"{name}.json").read_text(encoding="utf-8"))
    return pd.DataFrame([f["attributes"] for f in j["features"]])


def governorates() -> pd.DataFrame:
    """16 governorates: PCBS names and codes <-> COD-AB, checked by code."""
    adm2 = gpd.read_file(RAW / "boundaries" / "pse_admin2.shp")
    adm2 = adm2[adm2["adm2_srcid"].astype(str).str.startswith("PS")]
    loc = gpd.read_file(HUB / "localities_palestine.geojson")
    hub_codes = sorted(loc["GOVCODE"].dropna().unique())
    x = pd.read_excel(SCHOOLS_XLSX, header=None)
    names = x.iloc[8:25, [0, 15]].dropna()
    names = names[~names[15].isin(REGIONS)]
    rows = []
    for ar, en in names.itertuples(index=False):
        en_clean = en.rstrip("*").strip()
        cod = adm2[adm2["adm2_name"] == GOV_NAME_TO_CODAB[en_clean]].iloc[0]
        pcbs2 = cod["adm2_srcid"][-2:]
        hub = [c for c in hub_codes if c.endswith(pcbs2)]
        assert len(hub) == 1, (en, hub)
        rows.append({"geography_level": "governorate", "pcbs_code": hub[0], "pcbs_name_ar": ar.rstrip("*").strip(),
                     "pcbs_name_en": en_clean, "codab_pcode": cod["adm2_pcode"], "codab_srcid": cod["adm2_srcid"],
                     "codab_name": cod["adm2_name"], "parent_code": "WB" if cod["adm2_srcid"].startswith("PS01") else "GS",
                     "moe_locid": "", "moe_locname": "",
                     "match_method": "code (PCBS governorate code = last 2 digits of COD-AB adm2_srcid and of PCBS GOVCODE); name reviewed",
                     "note": "Jerusalem: PCBS school counts exclude schools run by the Israeli municipality" if en_clean == "Jerusalem" else ""})
    g = pd.DataFrame(rows)
    assert len(g) == 16 and g["pcbs_code"].is_unique and g["codab_pcode"].is_unique
    return g


def school_indicators(gov: pd.DataFrame) -> pd.DataFrame:
    x = pd.read_excel(SCHOOLS_XLSX, header=None)
    years = [str(v) for v in x.iloc[4, 1:15]]
    periods = [f"{y.split('/')[1]}/{y.split('/')[0]}" for y in years]   # "2012/2011" -> "2011/2012"
    by_en = gov.set_index("pcbs_name_en")
    rows, authority = [], None
    for i in range(5, 85):
        ar, en = x.iloc[i, 0], x.iloc[i, 15]
        if isinstance(en, str) and en in AUTHORITY:
            authority = AUTHORITY[en]
            continue
        en_clean = str(en).rstrip("*").strip()
        if en_clean in REGIONS:
            level, code, name_ar = REGIONS[en_clean]
        else:
            level, code, name_ar = "governorate", by_en.loc[en_clean, "pcbs_code"], by_en.loc[en_clean, "pcbs_name_ar"]
        for period, raw in zip(periods, x.iloc[i, 1:15]):
            raw = str(raw).strip()
            value, note = (np.nan, "'..' in the PCBS table: not available") if raw == ".." else \
                          (0.0, "'-' in the PCBS table: nil") if raw == "-" else (float(raw), "")
            if en_clean == "Jerusalem":
                note = (note + "; " if note else "") + "excludes schools run by the Israeli municipality and ministry"
            rows.append({"indicator": f"schools_{authority}",
                         "indicator_label_en": f"Number of schools ({authority.replace('_', ' ').replace('unrwa', 'UNRWA')}); excludes kindergartens",
                         "indicator_label_ar": f"عدد المدارس ({AUTHORITY_AR[authority]})، لا يشمل رياض الأطفال",
                         "geography_level": level, "geography_code": code, "geography_name_ar": name_ar,
                         "geography_name_en": en_clean, "period": period, "value": value, "unit": "schools",
                         "data_type": "administrative", **SCHOOLS_SOURCE, "note": note})
    t = pd.DataFrame(rows)
    assert len(t) == 4 * 19 * 14, len(t)
    return t


def locality_indicators() -> pd.DataFrame:
    man = _hub_manifest()["layers"]
    accessed = _hub_manifest()["downloaded_utc"][:10]
    rows = []
    cen = _hub_table("locality_population_2017")
    cen = cen[cen["Localities_Code"].astype(str).str.fullmatch(r"\d{8}")]   # a few rows carry a name, not a code
    names = locality_names()
    m = man["locality_population_2017"]
    for _, r in cen.iterrows():
        code = str(r["Localities_Code"])
        for col, ind, en, ar in [("Both_Sexes", "population_census", "Population, both sexes (census)", "عدد السكان، كلا الجنسين (تعداد)"),
                                 ("Males", "population_census_males", "Population, males (census)", "عدد السكان، ذكور (تعداد)"),
                                 ("Females", "population_census_females", "Population, females (census)", "عدد السكان، إناث (تعداد)")]:
            rows.append({"indicator": ind, "indicator_label_en": en, "indicator_label_ar": ar,
                         "geography_level": "locality", "geography_code": code,
                         "geography_name_ar": names.get(code, ("", ""))[0],
                         "geography_name_en": names[code][1] if code in names else r["Localities_Name"],
                         "period": "2017", "value": float(r[col]), "unit": "persons", "data_type": "census",
                         "source_title": f"PCBS, Population, Housing and Establishments Census 2017: {m['title']} (PCBS Spatial Data Download Hub)",
                         "source_url": m["item_url"], "accessed": accessed, "note": ""})
    est = _hub_table("locality_population_est")
    est = est[est["LOCCODE"].astype(str).str.fullmatch(r"\d{8}")]
    m = man["locality_population_est"]
    for _, r in est.iterrows():
        for year in range(2017, 2027):
            v = r[f"F{year}"]
            if pd.isna(v):          # 54 localities have no estimate in the layer: no row (the tool says "not published")
                continue
            rows.append({"indicator": "population_estimate", "indicator_label_en": "Estimated population (mid-year projection)",
                         "indicator_label_ar": "تقديرات عدد السكان (إسقاطات منتصف العام)",
                         "geography_level": "locality", "geography_code": str(r["LOCCODE"]),
                         "geography_name_ar": r["NAMEAR"], "geography_name_en": r["NAMEEN"], "period": str(year),
                         "value": float(round(v)), "unit": "persons", "data_type": "projection",
                         "source_title": f"PCBS: {m['title']} (PCBS Spatial Data Download Hub, data last edited {m['data_last_edit_utc'][:10]})",
                         "source_url": m["item_url"], "accessed": accessed,
                         "note": "rounded to whole persons from the hub value"})
    return pd.DataFrame(rows)


def locality_polygons() -> gpd.GeoDataFrame:
    loc = gpd.read_file(HUB / "localities_palestine.geojson")
    loc["LOCCODE"] = loc["LOCCODE"].astype(str).str.strip()
    coded = loc[loc["LOCCODE"].str.fullmatch(r"\d{8}")].copy()   # 6 depopulated villages (Latrun) carry no code
    assert coded["LOCCODE"].is_unique and coded["LOCCODE"].str[-6:].is_unique
    coded = coded.to_crs(config.CRS)
    coded["area_km2"] = (coded.area / 1e6).round(3)
    return coded[["LOCCODE", "GOVCODE", "NAMEAR", "NAMEEN", "NOTES", "area_km2", "geometry"]].rename(
        columns={"LOCCODE": "loc_code", "GOVCODE": "gov_code", "NAMEAR": "name_ar", "NAMEEN": "name_en", "NOTES": "notes_ar"})


_NAMES: dict | None = None


def locality_names() -> dict:
    global _NAMES
    if _NAMES is None:
        loc = gpd.read_file(HUB / "localities_palestine.geojson")
        loc = loc[loc["LOCCODE"].astype(str).str.strip().str.fullmatch(r"\d{8}")]
        _NAMES = {r.LOCCODE: (r.NAMEAR, r.NAMEEN) for r in loc.itertuples()}
    return _NAMES


def moe_westbank_links(polys: gpd.GeoDataFrame) -> pd.DataFrame:
    """Every MoE 2015 locality (locid, locname) -> PCBS locality, by code (last 6 digits of LOCCODE)."""
    moe = gpd.read_file(RAW / "schools_moe2015" / "schools_WB.shp")
    moe["locid"] = moe["locid"].fillna("").astype(str).str.strip()
    by6 = polys.set_index(polys["loc_code"].str[-6:])
    grp = moe[moe["locid"] != ""].groupby("locid")
    rows = []
    for locid, g in grp:
        key = locid.zfill(6)
        names = sorted({str(n).strip() for n in g["locname"].dropna() if str(n).strip()})
        hit = by6.loc[key] if key in by6.index else None
        rows.append({"moe_locid": locid, "moe_locnames": " | ".join(names), "n_schools": len(g),
                     "pcbs_loc_code": hit["loc_code"] if hit is not None else "",
                     "pcbs_name_ar": hit["name_ar"] if hit is not None else "",
                     "pcbs_name_en": hit["name_en"] if hit is not None else "",
                     "match": "code" if hit is not None else "no PCBS locality with this code",
                     "name_differs": bool(hit is not None and names and any(n.strip("*").strip() != hit["name_ar"].strip() for n in names))})
    return pd.DataFrame(rows).sort_values("moe_locid")


def school_localities(polys: gpd.GeoDataFrame) -> pd.DataFrame:
    """The 323 schools -> PCBS locality by point in polygon, checked against the MoE locid where present."""
    s = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer="schools")
    j = gpd.sjoin(s, polys[["loc_code", "name_ar", "name_en", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated(keep="first")]
    near = gpd.sjoin_nearest(s, polys[["loc_code", "name_ar", "geometry"]], how="left", distance_col="dist_m")
    near = near[~near.index.duplicated(keep="first")]
    by6 = polys.set_index(polys["loc_code"].str[-6:])
    rows = []
    for i, r in j.iterrows():
        moe_code = str(r["locality_code"]).strip() if pd.notna(r["locality_code"]) else ""
        moe_pcbs = by6.loc[moe_code.zfill(6), "loc_code"] if moe_code and moe_code.zfill(6) in by6.index else ""
        poly = r["loc_code"] if pd.notna(r["loc_code"]) else ""
        if poly and moe_pcbs:
            method = "polygon and MoE code agree" if poly == moe_pcbs else "polygon and MoE code DISAGREE: review"
        elif poly:
            method = "polygon (no MoE code)"
        elif moe_pcbs:
            method = "MoE code only: point outside every PCBS locality polygon"
        else:
            method = "unmatched: outside every PCBS locality polygon and no MoE code"
        code = poly or moe_pcbs
        rows.append({"school_id": r["school_id"], "source_id": r["source_id"], "moe_locid": moe_code,
                     "moe_locname": r["locality_name"] if pd.notna(r["locality_name"]) else "",
                     "pcbs_loc_code": code,
                     "pcbs_name_ar": by6.loc[code[-6:], "name_ar"] if code else "",
                     "pcbs_name_en": by6.loc[code[-6:], "name_en"] if code else "",
                     "method": method,
                     "nearest_loc_code": near.loc[i, "loc_code"] if not code else "",
                     "nearest_dist_m": round(float(near.loc[i, "dist_m"]), 1) if not code else np.nan})
    return pd.DataFrame(rows)


def crosswalk(gov: pd.DataFrame, polys: gpd.GeoDataFrame, moe: pd.DataFrame) -> pd.DataFrame:
    g2c = gov.set_index("pcbs_code")
    moe6 = moe.set_index(moe["pcbs_loc_code"])
    rows = [gov]
    loc = []
    for r in polys.itertuples():
        gr = g2c.loc[r.gov_code] if r.gov_code in g2c.index else None
        m = moe6.loc[r.loc_code] if r.loc_code in moe6.index else None
        loc.append({"geography_level": "locality", "pcbs_code": r.loc_code, "pcbs_name_ar": r.name_ar,
                    "pcbs_name_en": r.name_en, "codab_pcode": gr["codab_pcode"] if gr is not None else "",
                    "codab_srcid": gr["codab_srcid"] if gr is not None else "",
                    "codab_name": gr["codab_name"] if gr is not None else "", "parent_code": r.gov_code,
                    "moe_locid": m["moe_locid"] if m is not None else "", "moe_locname": m["moe_locnames"] if m is not None else "",
                    "match_method": "PCBS code; governorate from the first 4 digits; MoE locid = last 6 digits" if m is not None
                    else "PCBS code; governorate from the first 4 digits",
                    "note": r.notes_ar if isinstance(r.notes_ar, str) else ""})
    rows.append(pd.DataFrame(loc))
    return pd.concat(rows, ignore_index=True)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    gov = governorates()
    polys = locality_polygons()
    moe = moe_westbank_links(polys)
    ind = pd.concat([school_indicators(gov), locality_indicators()], ignore_index=True)[COLUMNS]
    ind.to_csv(OUT / "pcbs_indicators.csv", index=False, encoding="utf-8-sig")
    crosswalk(gov, polys, moe).to_csv(OUT / "crosswalk_geography.csv", index=False, encoding="utf-8-sig")
    polys.to_file(OUT / "localities_pcbs.gpkg", layer="localities", driver="GPKG")
    c = polys.copy()
    c["x"], c["y"] = c.representative_point().x.round(1), c.representative_point().y.round(1)
    ll = gpd.GeoSeries(c.representative_point(), crs=config.CRS).to_crs(4326)
    c["lon"], c["lat"] = ll.x.round(6), ll.y.round(6)
    c.drop(columns="geometry").to_csv(OUT / "localities_pcbs_gazetteer.csv", index=False, encoding="utf-8-sig")
    moe.to_csv(OUT / "moe_localities_westbank.csv", index=False, encoding="utf-8-sig")
    sl = school_localities(polys)
    sl.to_csv(OUT / "school_locality_nablus.csv", index=False, encoding="utf-8-sig")
    print(f"indicators: {len(ind)} rows, {ind['indicator'].nunique()} indicators")
    print(f"localities: {len(polys)} coded polygons; MoE West Bank locality codes: {len(moe)}, "
          f"matched {int((moe['match'] == 'code').sum())}")
    print("schools -> locality:", sl["method"].value_counts().to_dict())
    return 0


if __name__ == "__main__":
    sys.exit(main())
