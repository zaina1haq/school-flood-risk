"""Build the local gazetteer for `search_places` (MCP Part A, step A2).

    .venv\\Scripts\\python scripts\\build_gazetteer.py [--snapshot data/external/geonames/2026-12-13]

Inputs (all local, read only; nothing is changed):
- COD-AB ADM2 governorates   config.BOUNDARIES_ADM2_PATH           -> kind "governorate" (polygon)
- MoE schools 2015 (all WB)  data/raw/schools_moe2015/schools_WB   -> kind "school" (named point)
- MoE locality names + PCBS codes (fields locname / locid of the same list) -> kind "locality"
- GeoNames PS snapshot       data/external/geonames/<date>/PS_main.zip, PS_alternateNames.zip
                             -> kind "populated_place" (feature class P only, named point)

Outputs: config.GAZETTEER_PATH (CSV, UTF-8) and a build report next to it (.json) with sources,
dates, filters and the measured coverage.

Rules (approved 14 Dec):
- Never invent coordinates, boundaries or PCBS codes. A locality gets coordinates ONLY when one
  GeoNames populated place has the same normalised Arabic name AND lies within LINK_MAX_M of a
  school of that locality; otherwise it has no coordinates ("unlocated") and says why.
- GeoNames is not altered: feature class/code are kept (STLMT included). Filtering is explicit:
  only feature class P (populated places) is used. A GeoNames place linked to a MoE locality is
  kept in the file but marked hidden=True (shown through the locality, not twice).
- Governorate Arabic names are not in COD-AB v1 (adm2_name1 is empty), so the standard Arabic
  names below are added and documented.

F08 (15 Dec, after Basmala's PCBS handoff was verified): a locality that the GeoNames rule leaves
unlocated gets a location from the PCBS locality polygon ONLY when
  (1) the established code crosswalk links it (MoE locid -> PCBS LOCCODE,
      data/processed/pcbs/moe_localities_westbank.csv),
  (2) that PCBS polygon exists, is valid and non-empty in EPSG:28191, and
  (3) at least one of the locality's own MoE schools lies inside the polygon (consistency check of the
      code link; a QA rule, not a hazard threshold).
The location is the polygon's representative point (always inside it): `location_method =
"pcbs_polygon_representative_point"`. It is NOT a verified settlement centre; it stays a named point
(a radius is still required). The English name is the official PCBS name (`name_en_source`).
GeoNames-linked localities keep their GeoNames point (`location_method = "geonames_point"`); PCBS
and GeoNames records are never merged by name. Without the PCBS files the build runs as before.

Camps, landmarks and Arabic aliases (16 Dec):
- A refugee camp that PCBS publishes as a West Bank locality but that has no school in the MoE list was
  missing (Balata, the two Askar camps, Ein Beit el-Ma, ...). It is added as kind "refugee_camp" with the
  PCBS name and code and the representative point of its PCBS polygon (same method as F08). Its name
  without the word "camp" is an alias, so "بلاطة" asks: the old village or the camp?
- mcp_server/curated_places.json (tracked) holds Arabic aliases for GeoNames places that have only a
  Latin name, and landmarks / university campuses from OpenStreetMap (ODbL). The build checks each
  landmark point against the PCBS locality it must lie in and fails on a mismatch.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import geopandas as gpd
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src import config                                     # noqa: E402
from src.grid import cell_of, polygon_mask, read_raster    # noqa: E402
from mcp_server.gazetteer import normalize                 # noqa: E402

MOE_WB_PATH = config.DATA_RAW / "schools_moe2015" / "schools_WB.shp"
LINK_MAX_M = 3000.0          # matching QA tolerance (not a hazard threshold); documented in MCP_TOOLS.md
PCBS_LOCALITIES_PATH = config.DATA_PROCESSED / "pcbs" / "localities_pcbs.gpkg"        # Basmala, H7 (F08)
PCBS_MOE_LINKS_PATH = config.DATA_PROCESSED / "pcbs" / "moe_localities_westbank.csv"
CURATED_PATH = ROOT / "mcp_server" / "curated_places.json"      # verified aliases and landmarks (16 Dec)
CAMP_AR, CAMP_EN = "مخيم", "Camp"

# Standard Arabic governorate names + common spellings (COD-AB v1 has no Arabic names).
GOVERNORATE_NAMES = {
    "PSE.001.001": ("جنين", ["Jenin", "Janin", "Jineen"]),
    "PSE.001.002": ("طوباس", ["Tubas", "Tubas and Northern Valleys", "طوباس والأغوار الشمالية"]),
    "PSE.001.003": ("طولكرم", ["Tulkarm", "Tulkarem", "Tul Karm"]),
    "PSE.001.004": ("نابلس", ["Nablus", "Nabulus", "Nablous"]),
    "PSE.001.005": ("قلقيلية", ["Qalqilya", "Qalqiliya", "Qalqilia", "Kalkilya"]),
    "PSE.001.006": ("سلفيت", ["Salfit", "Salfeet"]),
    "PSE.001.007": ("رام الله والبيرة", ["Ramallah", "Ramallah and Al-Bireh", "Ramallah & Al Bireh", "رام الله"]),
    "PSE.001.008": ("أريحا", ["Jericho", "Jericho and Al Aghwar", "Ariha", "أريحا والأغوار"]),
    "PSE.001.009": ("القدس", ["Jerusalem", "Al-Quds", "Al Quds"]),
    "PSE.001.010": ("بيت لحم", ["Bethlehem", "Beit Lahm"]),
    "PSE.001.011": ("الخليل", ["Hebron", "Al-Khalil", "Al Khalil"]),
    "PSE.002.001": ("شمال غزة", ["North Gaza"]),
    "PSE.002.002": ("غزة", ["Gaza"]),
    "PSE.002.003": ("دير البلح", ["Deir Al-Balah", "Deir al Balah", "Dayr al Balah"]),
    "PSE.002.004": ("خان يونس", ["Khan Younis", "Khan Yunis"]),
    "PSE.002.005": ("رفح", ["Rafah"]),
    "XJL": ("اللطرون", ["Latrun", "Latrun No Man's Land"]),
}
ALT_SKIP_LANGS = {"link", "wkdt", "post", "unlc", "iata", "icao", "faac", "tcid", "fr_1793"}
GN_MAIN_COLS = ["geonameid", "name", "asciiname", "alternatenames", "lat", "lon", "fclass", "fcode",
                "cc", "cc2", "admin1", "admin2", "admin3", "admin4", "population", "elevation",
                "dem", "timezone", "modified"]
GN_ALT_COLS = ["altid", "geonameid", "lang", "altname", "preferred", "short", "colloquial",
               "historic", "from", "to"]
COLUMNS = ["place_id", "kind", "geometry_type", "name_ar", "name_en", "aliases", "source", "source_id",
           "source_date", "pcbs_code", "locality_name", "adm2_pcode", "governorate_en", "governorate_ar",
           "lat", "lon", "x", "y", "in_study_area", "in_nablus_governorate", "fcode", "population",
           "school_id", "n_schools", "hidden", "linked_to", "link_status", "link_distance_m", "notes",
           "location_method", "location_check", "name_en_source", "name_ar_source"]


def _read_zip_txt(path: Path, cols) -> pd.DataFrame:
    with zipfile.ZipFile(path) as z:
        name = [n for n in z.namelist() if n.endswith(".txt") and "readme" not in n.lower()][0]
        raw = z.read(name).decode("utf-8")
    return pd.read_csv(io.StringIO(raw), sep="\t", header=None, names=cols, dtype=str,
                       keep_default_na=False, quoting=3)


def _uniq(names) -> list[str]:
    out, seen = [], set()
    for n in names:
        if isinstance(n, str) and n.strip() and n.strip() not in seen:
            seen.add(n.strip())
            out.append(n.strip())
    return out


def _is_arabic(s: str) -> bool:
    return any("؀" <= c <= "ۿ" for c in s)


def _study_flags(gdf: gpd.GeoDataFrame, S: np.ndarray, gov: gpd.GeoDataFrame):
    """Point flags: valid S cell (study area), governorate pcode, inside Nablus governorate."""
    row, col = cell_of(gdf.geometry.x.values, gdf.geometry.y.values)
    inside = row >= 0
    valid = np.zeros(len(gdf), bool)
    valid[inside] = np.isfinite(S[row[inside], col[inside]])
    j = gpd.sjoin(gdf[["geometry"]], gov[["adm2_pcode", "geometry"]], how="left", predicate="within")
    j = j[~j.index.duplicated()]
    pcode = j["adm2_pcode"].reindex(gdf.index).fillna("").values
    return valid, pcode, pcode == config.NABLUS_ADM2_PCODE


def _pcbs_locations(unlocated: list, S: np.ndarray, gov: gpd.GeoDataFrame) -> tuple[dict, dict]:
    """F08: PCBS polygon location for each locality the GeoNames rule left unlocated (rules in the docstring).

    Returns ({locid: {...ok, check, code, names, x, y, lat, lon, flags}}, report). Empty without the files.
    """
    if not (PCBS_LOCALITIES_PATH.exists() and PCBS_MOE_LINKS_PATH.exists()):
        return {}, {"used": False, "reason": "PCBS locality files not present"}
    polys = gpd.read_file(PCBS_LOCALITIES_PATH, layer="localities")
    if polys.crs is None or polys.crs.to_epsg() != 28191:
        raise ValueError(f"{PCBS_LOCALITIES_PATH.name}: CRS {polys.crs} is not EPSG:28191")
    if polys.loc_code.duplicated().any():
        raise ValueError(f"{PCBS_LOCALITIES_PATH.name}: duplicate locality codes")
    polys = polys.set_index("loc_code")
    links = pd.read_csv(PCBS_MOE_LINKS_PATH, dtype=str)
    code_of = dict(zip(links.moe_locid, links.pcbs_loc_code))
    out, counts = {}, {}
    for L in unlocated:
        grp, locid = L["grp"], L["locid"]
        code = code_of.get(locid)
        if not code or code not in polys.index:
            out[locid] = {"ok": False, "check": "no PCBS polygon for its code"}
        else:
            g = polys.at[code, "geometry"]
            if g is None or g.is_empty or not g.is_valid:
                out[locid] = {"ok": False, "check": f"PCBS polygon {code} empty or invalid"}
            else:
                inside = int(grp.within(g).sum())
                check = f"{inside} of {len(grp)} schools of this locality inside PCBS polygon {code}"
                if inside == 0:
                    check += f" (nearest {float(grp.distance(g).min()):.0f} m outside)"
                    out[locid] = {"ok": False, "check": check}
                else:
                    pt = gpd.GeoDataFrame(geometry=[g.representative_point()], crs=config.CRS)
                    valid, pcode, nablus = _study_flags(pt, S, gov)
                    ll = pt.to_crs(4326).geometry.iloc[0]
                    out[locid] = {"ok": True, "check": check, "code": code, "name_ar": polys.at[code, "name_ar"],
                                  "name_en": polys.at[code, "name_en"], "x": pt.geometry.iloc[0].x,
                                  "y": pt.geometry.iloc[0].y, "lat": ll.y, "lon": ll.x, "adm2_pcode": pcode[0],
                                  "in_study_area": bool(valid[0]), "in_nablus": bool(nablus[0])}
        key = "located" if out[locid]["ok"] else "not_located"
        counts[key] = counts.get(key, 0) + 1
    report = {"used": True, "files": [PCBS_LOCALITIES_PATH.relative_to(config.ROOT).as_posix(),
                                      PCBS_MOE_LINKS_PATH.relative_to(config.ROOT).as_posix()],
              "unlocated_by_geonames_rule": len(unlocated), **counts,
              "not_located": {k: v["check"] for k, v in out.items() if not v["ok"]}}
    return out, report


def _camp_names(name_ar: str, name_en: str) -> tuple[str, str, list]:
    """Clean PCBS camp name (its brackets are stored in visual order) and its aliases."""
    ar = re.sub(r"[()]\s*([^()]+?)\s*[()]", r" (\1)", name_ar or "").strip()
    ar = re.sub(r"\s+", " ", ar)
    en = (name_en or "").strip()
    base_ar, base_en = ar.split("(")[0].strip(), en.split("(")[0].strip()
    short_ar = base_ar.removeprefix(CAMP_AR).strip()
    short_en = base_en.removesuffix(CAMP_EN).strip()
    return ar, en, _uniq([base_ar, base_en, short_ar, short_en])


def _pcbs_camps(S: np.ndarray, gov: gpd.GeoDataFrame, gov_en: dict, gov_ar: dict) -> list[dict]:
    """West Bank camps published by PCBS that no MoE locality code points to (see the docstring)."""
    if not (PCBS_LOCALITIES_PATH.exists() and PCBS_MOE_LINKS_PATH.exists()):
        return []
    polys = gpd.read_file(PCBS_LOCALITIES_PATH, layer="localities")
    linked = set(pd.read_csv(PCBS_MOE_LINKS_PATH, dtype=str).pcbs_loc_code.dropna())
    camps = polys[polys.loc_code.str.startswith("1") & polys.name_ar.fillna("").str.startswith(CAMP_AR)
                  & ~polys.loc_code.isin(linked)]
    rows = []
    for c in camps.itertuples():
        if c.geometry is None or c.geometry.is_empty or not c.geometry.is_valid:
            continue
        pt = gpd.GeoDataFrame(geometry=[c.geometry.representative_point()], crs=config.CRS)
        valid, pcode, nablus = _study_flags(pt, S, gov)
        ll = pt.to_crs(4326).geometry.iloc[0]
        ar, en, aliases = _camp_names(c.name_ar, c.name_en)
        rows.append(dict(place_id=f"pcbs:{c.loc_code}", kind="refugee_camp", geometry_type="named_point", name_ar=ar,
                         name_en=en, aliases=aliases, source="pcbs_localities", source_id=c.loc_code,
                         source_date="PCBS locality polygons (hub), downloaded 2026-12-14", pcbs_code=c.loc_code,
                         locality_name=ar, adm2_pcode=pcode[0], governorate_en=gov_en.get(pcode[0], ""),
                         governorate_ar=gov_ar.get(pcode[0], ""), lat=ll.y, lon=ll.x, x=pt.geometry.iloc[0].x,
                         y=pt.geometry.iloc[0].y, in_study_area=bool(valid[0]), in_nablus_governorate=bool(nablus[0]),
                         hidden=False, link_status="pcbs_polygon", linked_to=f"pcbs:{c.loc_code}",
                         location_method="pcbs_polygon_representative_point", name_en_source="PCBS locality polygons (hub)",
                         name_ar_source="pcbs",
                         notes=f"location = a representative point inside PCBS locality polygon {c.loc_code}; no school of the "
                               "MoE 2015 list carries this locality code"))
    return rows


def _apply_curated(rows: list[dict], S: np.ndarray, gov: gpd.GeoDataFrame, gov_en: dict, gov_ar: dict) -> dict:
    """Add the verified aliases and landmarks of curated_places.json to `rows` (checked, never guessed)."""
    cur = json.loads(CURATED_PATH.read_text(encoding="utf-8"))
    by_id = {r["place_id"]: r for r in rows}
    for a in cur["aliases"]:
        r = by_id.get(a["place_id"])
        if r is None:
            raise ValueError(f"curated alias: {a['place_id']} is not in the gazetteer")
        if a.get("name_ar"):
            if r.get("name_ar"):
                raise ValueError(f"curated alias: {a['place_id']} already has an Arabic name ({r['name_ar']})")
            r["name_ar"], r["name_ar_source"] = a["name_ar"], "osm"
        r["aliases"] = _uniq(r["aliases"] + a["aliases"])
        r["notes"] = f"{r['notes']}; curated alias: {a['evidence']}"
    polys = (gpd.read_file(PCBS_LOCALITIES_PATH, layer="localities").set_index("loc_code")
             if PCBS_LOCALITIES_PATH.exists() else None)
    for p in cur["places"]:
        pt = gpd.GeoDataFrame(geometry=gpd.points_from_xy([p["lon"]], [p["lat"]]), crs=4326).to_crs(config.CRS)
        code, check = p["expected_pcbs_locality"], "PCBS polygons not present: location not cross-checked"
        if polys is not None:
            if not polys.at[code, "geometry"].contains(pt.geometry.iloc[0]):
                raise ValueError(f"curated place {p['place_id']} is not inside PCBS locality {code}")
            check = f"inside PCBS locality polygon {code} ({polys.at[code, 'name_ar']})"
        valid, pcode, nablus = _study_flags(pt, S, gov)
        rows.append(dict(place_id=p["place_id"], kind=p["kind"], geometry_type="named_point", name_ar=p["name_ar"],
                         name_en=p["name_en"], aliases=_uniq(p["aliases"]), source="osm", source_id=p["osm"],
                         source_date=f"OpenStreetMap, {cur['osm_snapshot_utc']}", adm2_pcode=pcode[0],
                         governorate_en=gov_en.get(pcode[0], ""), governorate_ar=gov_ar.get(pcode[0], ""),
                         lat=p["lat"], lon=p["lon"], x=pt.geometry.iloc[0].x, y=pt.geometry.iloc[0].y,
                         in_study_area=bool(valid[0]), in_nablus_governorate=bool(nablus[0]), hidden=False,
                         location_method=p["location_method"], location_check=check, name_ar_source="osm",
                         notes=f"OSM {p['osm']}, tagged name: {p['osm_name']}; {cur['osm_credit']}"))
    return {"file": CURATED_PATH.relative_to(ROOT).as_posix(), "aliases": len(cur["aliases"]), "places": len(cur["places"])}


def build(snapshot: Path, out: Path) -> dict:
    S, _ = read_raster(config.S_PATH)
    gov = gpd.read_file(config.BOUNDARIES_ADM2_PATH).to_crs(config.CRS)
    gov_en = dict(zip(gov.adm2_pcode, gov.adm2_name))
    gov_ar = {k: v[0] for k, v in GOVERNORATE_NAMES.items()}
    rows = []

    # 1. governorates ------------------------------------------------------------------
    gov_ll = gov.to_crs(4326)
    for i, g in gov.iterrows():
        mask = polygon_mask([g.geometry]).astype(bool)
        share = float(np.isfinite(S[mask]).mean()) if mask.any() else 0.0
        lp = gov_ll.geometry.iloc[i].representative_point()
        ar, aliases = GOVERNORATE_NAMES[g.adm2_pcode]
        rows.append(dict(place_id=f"gov:{g.adm2_pcode}", kind="governorate", geometry_type="polygon",
                         name_ar=ar, name_en=g.adm2_name, aliases=_uniq(aliases + [g.adm2_srcid]),
                         source="codab", source_id=g.adm2_pcode, source_date="COD-AB v1 (valid from 2023-10-19)",
                         adm2_pcode=g.adm2_pcode, governorate_en=g.adm2_name, governorate_ar=ar,
                         lat=lp.y, lon=lp.x, in_study_area=share > 0, in_nablus_governorate=g.adm2_pcode == config.NABLUS_ADM2_PCODE,
                         notes=f"polygon; lat/lon is a label point inside it; valid-data share of its cells {share:.3f}"))

    # 2. schools (all West Bank MoE 2015) ---------------------------------------------------
    w = gpd.read_file(MOE_WB_PATH).to_crs(config.CRS)
    w["schid"] = w["schid"].astype(str)
    prim = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer=config.SCHOOLS_PRIMARY_LAYER)
    prim_id = dict(zip(prim["source_id"].astype(str), prim["school_id"]))
    valid, pcode, nablus = _study_flags(w, S, gov)
    w_ll = w.to_crs(4326)
    for k, (i, s) in enumerate(w.iterrows()):
        sid = prim_id.get(s.schid, "")
        loc = s.locid if isinstance(s.locid, str) and s.locid else ""
        ar_field = s.Arabic_sch if isinstance(s.Arabic_sch, str) else ""
        latin_in_ar = bool(ar_field) and not _is_arabic(ar_field)   # source quirk: Latin text in the Arabic field
        note = "; ".join(x for x in ["" if loc else "no PCBS locality code in the MoE list",
                                     "the MoE Arabic-name field contains Latin text (kept as an alias)" if latin_in_ar else ""] if x)
        rows.append(dict(place_id=f"sch:{s.schid}", kind="school", geometry_type="named_point",
                         name_ar="" if latin_in_ar else ar_field, name_en=s.English_Sc or "",
                         aliases=_uniq([sid, s.schid] + ([ar_field] if latin_in_ar else [])), source="moe_schools", source_id=s.schid,
                         source_date="2015", pcbs_code=loc, locality_name=s.locname or "",
                         adm2_pcode=pcode[k], governorate_en=gov_en.get(pcode[k], ""), governorate_ar=gov_ar.get(pcode[k], ""),
                         lat=w_ll.geometry.iloc[k].y, lon=w_ll.geometry.iloc[k].x, x=s.geometry.x, y=s.geometry.y,
                         in_study_area=bool(valid[k]), in_nablus_governorate=bool(nablus[k]), school_id=sid,
                         notes=note))

    # 3. GeoNames populated places (class P), unaltered ------------------------------------------
    main = _read_zip_txt(snapshot / "PS_main.zip", GN_MAIN_COLS)
    alt = _read_zip_txt(snapshot / "PS_alternateNames.zip", GN_ALT_COLS)
    n_all = len(main)
    P = main[main.fclass == "P"].copy()
    alt = alt[alt.geonameid.isin(P.geonameid) & ~alt.lang.isin(ALT_SKIP_LANGS)]
    alt_by = alt.groupby("geonameid")
    gp = gpd.GeoDataFrame(P, geometry=gpd.points_from_xy(P.lon.astype(float), P.lat.astype(float)), crs=4326).to_crs(config.CRS)
    gvalid, gpcode, gnablus = _study_flags(gp, S, gov)
    gn_rows = {}
    for k, (_, g) in enumerate(gp.iterrows()):
        a = alt_by.get_group(g.geonameid) if g.geonameid in alt_by.groups else alt.iloc[0:0]
        ar = a[(a.lang == "ar")].sort_values("preferred", ascending=False).altname.tolist()
        ar += [n for n in a.altname if _is_arabic(n) and n not in ar]
        names = _uniq([g["name"], g.asciiname] + g.alternatenames.split(",") + a.altname.tolist())
        gn_rows[g.geonameid] = dict(
            place_id=f"gn:{g.geonameid}", kind="populated_place", geometry_type="named_point",
            name_ar=ar[0] if ar else "", name_en=g["name"], aliases=names, source="geonames",
            source_id=g.geonameid, source_date=f"GeoNames PS snapshot {snapshot.name}; record modified {g.modified}",
            adm2_pcode=gpcode[k], governorate_en=gov_en.get(gpcode[k], ""), governorate_ar=gov_ar.get(gpcode[k], ""),
            lat=float(g.lat), lon=float(g.lon), x=g.geometry.x, y=g.geometry.y,
            in_study_area=bool(gvalid[k]), in_nablus_governorate=bool(gnablus[k]), fcode=g.fcode,
            population=int(g.population or 0) or "", hidden=False,
            notes=f"GeoNames feature class P, code {g.fcode}; admin1 {g.admin1 or '-'}")

    # 4. MoE localities (PCBS code + name) and their GeoNames link -------------------------------
    ar_key = {}                                            # normalised Arabic name -> [geonameid]
    for gid, r in gn_rows.items():
        for n in r["aliases"] + [r["name_ar"]]:
            if _is_arabic(n):
                ar_key.setdefault(normalize(n), set()).add(gid)
    loc_groups = w[w.locid.notna() & (w.locid != "")].groupby("locid")
    link_count = {}
    loc_rows = []
    for locid, grp in loc_groups:
        names = grp.locname.dropna().mode()
        name = names.iat[0] if len(names) else ""
        keys = {normalize(name), normalize(name.split("(")[0])} - {""}
        cands = set().union(*[ar_key.get(k, set()) for k in keys]) if keys else set()
        status, linked, dist = ("no_name_match" if name else "no_name_in_source", None, None)
        if cands:
            within = []
            for gid in cands:
                r = gn_rows[gid]
                d = float(np.min(np.hypot(grp.geometry.x - r["x"], grp.geometry.y - r["y"])))
                if d <= LINK_MAX_M:
                    within.append((d, gid))
            if len(within) == 1:
                status, linked, dist = "linked", within[0][1], within[0][0]
            elif len(within) > 1:
                status = "ambiguous_link"
            else:
                status = "name_match_too_far"
        loc_rows.append(dict(locid=locid, name=name, grp=grp, status=status, linked=linked, dist=dist))
        if linked:
            link_count[linked] = link_count.get(linked, 0) + 1
    for L in loc_rows:
        if L["linked"] and link_count[L["linked"]] > 1:     # one GeoNames place claimed twice -> unsafe
            L["status"], L["linked"], L["dist"] = "ambiguous_link", None, None
    pcbs_loc, pcbs_info = _pcbs_locations([L for L in loc_rows if not L["linked"]], S, gov)
    for L in loc_rows:
        grp, gid = L["grp"], L["linked"]
        sch_pcodes = pd.Series(_study_flags(grp, S, gov)[1])
        base = dict(place_id=f"loc:{L['locid']}", kind="locality", name_ar=L["name"],
                    source="moe_schools", source_id=L["locid"], source_date="2015", pcbs_code=L["locid"],
                    locality_name=L["name"], n_schools=len(grp), link_status=L["status"], hidden=False)
        aliases = [n for n in grp.locname.dropna().unique() if n != L["name"]]
        if gid:
            r = gn_rows[gid]
            r["hidden"], r["linked_to"] = True, f"loc:{L['locid']}"
            base.update(geometry_type="named_point", name_en=r["name_en"], aliases=_uniq(aliases + r["aliases"]),
                        adm2_pcode=r["adm2_pcode"], governorate_en=r["governorate_en"], governorate_ar=r["governorate_ar"],
                        lat=r["lat"], lon=r["lon"], x=r["x"], y=r["y"], in_study_area=r["in_study_area"],
                        in_nablus_governorate=r["in_nablus_governorate"], fcode=r["fcode"], population=r["population"],
                        linked_to=f"gn:{gid}", link_distance_m=round(L["dist"], 1), location_method="geonames_point",
                        notes=f"location from GeoNames {gid} (same Arabic name, {L['dist']:.0f} m from a school of this locality)")
        elif L["locid"] in pcbs_loc and pcbs_loc[L["locid"]]["ok"]:
            q = pcbs_loc[L["locid"]]
            base.update(geometry_type="named_point", name_en=q["name_en"],
                        aliases=_uniq(aliases + [q["name_ar"], q["name_en"]]),
                        adm2_pcode=q["adm2_pcode"], governorate_en=gov_en.get(q["adm2_pcode"], ""),
                        governorate_ar=gov_ar.get(q["adm2_pcode"], ""), lat=q["lat"], lon=q["lon"], x=q["x"], y=q["y"],
                        in_study_area=q["in_study_area"], in_nablus_governorate=q["in_nablus"],
                        link_status="pcbs_polygon", linked_to=f"pcbs:{q['code']}",
                        location_method="pcbs_polygon_representative_point", location_check=q["check"],
                        name_en_source="PCBS locality polygons (hub)",
                        notes=(f"location = a representative point inside PCBS locality polygon {q['code']} "
                               f"(not a settlement centre); GeoNames rule: {L['status']}; {q['check']}"))
        else:
            pc = sch_pcodes[sch_pcodes != ""].mode()
            pc = pc.iat[0] if len(pc) else ""
            base.update(geometry_type="unlocated", name_en="", aliases=_uniq(aliases), adm2_pcode=pc,
                        governorate_en=gov_en.get(pc, ""), governorate_ar=gov_ar.get(pc, ""),
                        in_study_area=None, in_nablus_governorate=pc == config.NABLUS_ADM2_PCODE,
                        location_check=pcbs_loc.get(L["locid"], {}).get("check", ""),
                        notes=f"no verified location ({L['status']}"
                              + (f"; PCBS polygon not used: {pcbs_loc[L['locid']]['check']}" if L["locid"] in pcbs_loc else "")
                              + "); governorate taken from its schools")
        rows.append(base)
    rows += list(gn_rows.values())
    camps = _pcbs_camps(S, gov, gov_en, gov_ar)                    # 16 Dec: camps, aliases, landmarks
    rows += camps
    curated = _apply_curated(rows, S, gov, gov_en, gov_ar)

    df = pd.DataFrame(rows).reindex(columns=COLUMNS)
    default_method = {"governorate": "codab_polygon", "school": "moe_school_point", "populated_place": "geonames_point"}
    df["location_method"] = df.location_method.fillna(df.kind.map(default_method))   # unlocated localities stay empty
    df["aliases"] = df["aliases"].map(lambda v: json.dumps(v if isinstance(v, list) else [], ensure_ascii=False))
    assert df.place_id.is_unique
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8")

    loc = df[df.kind == "locality"]
    nab_loc = loc[loc.pcbs_code.str.startswith("15")]
    report = {
        "built_local": datetime.now(ZoneInfo(config.RAIN_TIMEZONE)).isoformat(timespec="seconds"),
        "sources": {"codab": str(config.BOUNDARIES_ADM2_PATH.relative_to(config.ROOT)),
                    "moe_schools": str(MOE_WB_PATH.relative_to(config.ROOT)),
                    "geonames_snapshot": str(snapshot.relative_to(config.ROOT)) if snapshot.is_relative_to(config.ROOT) else str(snapshot)},
        "geonames_manifest": json.loads((snapshot / "manifest.json").read_text(encoding="utf-8"))
        if (snapshot / "manifest.json").exists() else None,
        "filters": {"geonames": "feature class P only (all feature codes kept, STLMT included); "
                                "a P place linked to a MoE locality is hidden (shown through the locality)",
                    "link_rule": f"same normalised Arabic name and within {LINK_MAX_M:g} m of a school of the locality; "
                                 "exactly one candidate; a GeoNames place claimed by two localities is not linked"},
        "counts": {
            "rows": len(df), "by_kind": df.kind.value_counts().to_dict(),
            "geonames_all_features": n_all, "geonames_P": len(gn_rows),
            "geonames_P_west_bank_study_area": int(sum(r["in_study_area"] for r in gn_rows.values())),
            "geonames_P_with_arabic_name": int(sum(bool(r["name_ar"]) for r in gn_rows.values())),
            "geonames_P_fcode": pd.Series([r["fcode"] for r in gn_rows.values()]).value_counts().to_dict(),
            "schools": int((df.kind == "school").sum()),
            "schools_in_study_area": int(df[(df.kind == "school")].in_study_area.eq(True).sum()),
            "schools_arabic_field_latin": int(df[(df.kind == "school")].notes.fillna("").str.contains("Latin text").sum()),
            "schools_without_pcbs_code": int(((df.kind == "school") & (df.pcbs_code.fillna("") == "")).sum()),
            "schools_in_primary_layer": int(((df.kind == "school") & (df.school_id.fillna("") != "")).sum()),
            "localities": len(loc), "locality_link_status": loc.link_status.value_counts().to_dict(),
            "nablus_localities": len(nab_loc), "nablus_locality_link_status": nab_loc.link_status.value_counts().to_dict(),
            "locality_location_method": loc.location_method.fillna("none").value_counts().to_dict(),
            "nablus_locality_location_method": nab_loc.location_method.fillna("none").value_counts().to_dict(),
        },
        "pcbs_locations": pcbs_info,
        "pcbs_camps_added": [c["source_id"] for c in camps],
        "curated": curated,
    }
    out.with_suffix(".json").write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    snaps = sorted(p for p in config.GEONAMES_SNAPSHOT_DIR.glob("*") if (p / "PS_main.zip").exists())
    ap.add_argument("--snapshot", type=Path, default=snaps[-1] if snaps else None)
    ap.add_argument("--out", type=Path, default=config.GAZETTEER_PATH)
    a = ap.parse_args(argv)
    if a.snapshot is None:
        sys.exit(f"no GeoNames snapshot in {config.GEONAMES_SNAPSHOT_DIR} (see docs/DATA_SOURCES.md)")
    rep = build(a.snapshot.resolve(), a.out)
    print(json.dumps(rep["counts"], ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
