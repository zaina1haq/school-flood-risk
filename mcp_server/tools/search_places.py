"""Tool `search_places`: find a governorate, city, town, village, locality or school by name.

Local only (gazetteer built by scripts/build_gazetteer.py); Arabic and English; spelling
variants; prefix mode for autocomplete. It never chooses for the user when the match is not
certain: see `mcp_server.gazetteer` for the match tiers and the resolution rule.
"""
from __future__ import annotations

import json
from pathlib import PureWindowsPath

from mcp_server import gazetteer as gz
from mcp_server.responses import error, ok, source

TOOL = "search_places"
KINDS = ("governorate", "locality", "school", "populated_place", "refugee_camp", "university", "landmark")
MAX_LIMIT = 50
MAX_QUERY_LEN = 100

PPLX_LABEL = ("neighbourhood or part of a city (GeoNames)", "حي أو جزء من مدينة (GeoNames)")

KIND_LABEL = {
    "governorate": ("governorate", "محافظة"),
    "locality": ("locality (Ministry of Education list, PCBS code)", "تجمع سكاني (قائمة وزارة التربية، رمز الإحصاء)"),
    "school": ("school (Ministry of Education 2015)", "مدرسة (وزارة التربية 2015)"),
    "populated_place": ("city, town or village (GeoNames)", "مدينة أو بلدة أو قرية (GeoNames)"),
    "refugee_camp": ("refugee camp (PCBS locality)", "مخيم (تجمع سكاني حسب الجهاز المركزي للإحصاء)"),
    "university": ("university campus (OpenStreetMap)", "حرم جامعي (OpenStreetMap)"),
    "landmark": ("landmark (OpenStreetMap)", "معلم (OpenStreetMap)"),
}
GEOM_LABEL = {
    "polygon": ("area with a boundary: can be analysed directly",
                "منطقة لها حدود: يمكن تحليلها مباشرة"),
    "named_point": ("a point without a boundary: give a distance (e.g. 500 m) to analyse around it",
                    "نقطة بدون حدود: حدّد مسافة (مثل 500 م) لتحليل ما حولها"),
    "unlocated": ("name and code known, but no verified location: cannot be shown on the map",
                  "الاسم والرمز معروفان لكن لا يوجد موقع موثّق: لا يمكن عرضه على الخريطة"),
}


def _val(v):
    if v is None or (isinstance(v, float) and v != v) or v == "":
        return None
    return v


def place_record(p) -> dict:
    """Simple + technical description of one gazetteer row (also used by resolve_study_area)."""
    kind, geom = p["kind"], p["geometry_type"]
    simple = {
        "place_id": p["place_id"], "kind": kind,
        "kind_en": KIND_LABEL[kind][0], "kind_ar": KIND_LABEL[kind][1],
        "name_ar": _val(p.get("name_ar")), "name_en": _val(p.get("name_en")),
        "governorate_en": _val(p.get("governorate_en")), "governorate_ar": _val(p.get("governorate_ar")),
        "locality_name": _val(p.get("locality_name")) if kind == "school" else None,
        "what_it_is_en": GEOM_LABEL[geom][0], "what_it_is_ar": GEOM_LABEL[geom][1],
        "in_study_area": _val(p.get("in_study_area")),
        "in_school_layer_coverage": _val(p.get("in_nablus_governorate")),
        "location_method": _val(p.get("location_method")),
    }
    if kind == "populated_place" and p.get("fcode") == "PPLX":                         # section of a populated place
        simple["kind_en"], simple["kind_ar"] = PPLX_LABEL
    if simple["location_method"] == "pcbs_polygon_representative_point":          # F08 (15 Dec)
        simple["what_it_is_en"] = ("a point inside the PCBS locality boundary (a representative point, not the town "
                                   "centre): give a distance (e.g. 500 m) to analyse around it")
        simple["what_it_is_ar"] = ("نقطة داخل حدود التجمع حسب الجهاز المركزي للإحصاء (نقطة تمثيلية وليست مركز البلدة): "
                                   "حدّد مسافة (مثل 500 م) لتحليل ما حولها")
    if simple["in_study_area"] is False:
        simple["what_it_is_en"] = "outside the study area (the flood data cover the West Bank only): cannot be analysed"
        simple["what_it_is_ar"] = "خارج منطقة الدراسة (بيانات الفيضان تغطي الضفة الغربية فقط): لا يمكن تحليله"
    technical = {
        "geometry_type": geom, "lat": _val(p.get("lat")), "lon": _val(p.get("lon")),
        "x": _val(p.get("x")), "y": _val(p.get("y")),
        "source": p["source"], "source_id": _val(p.get("source_id")), "source_date": _val(p.get("source_date")),
        "pcbs_code": _val(p.get("pcbs_code")), "adm2_pcode": _val(p.get("adm2_pcode")),
        "school_id": _val(p.get("school_id")), "n_schools": _val(p.get("n_schools")),
        "geonames_feature_code": _val(p.get("fcode")), "population_geonames": _val(p.get("population")),
        "linked_to": _val(p.get("linked_to")), "link_status": _val(p.get("link_status")),
        "link_distance_m": _val(p.get("link_distance_m")), "notes": _val(p.get("notes")),
        "location_method": _val(p.get("location_method")), "location_check": _val(p.get("location_check")),
        "name_en_source": _val(p.get("name_en_source")), "name_ar_source": _val(p.get("name_ar_source")),
        "aliases": json.loads(p.get("aliases") or "[]")[:15],
    }
    return {"simple": simple, "technical": technical}


def _feature(rec, extra):
    t = rec["technical"]
    if t["lat"] is None or t["lon"] is None:
        return None
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [t["lon"], t["lat"]]},
            "properties": {**{k: rec["simple"][k] for k in ("place_id", "kind", "name_ar", "name_en")},
                           "geometry_type": t["geometry_type"], **extra}}


def _messages(resolution, recs, query):
    n = len(recs)
    if resolution == "resolved":
        s = recs[0]["simple"]
        name = s["name_ar"] or s["name_en"]
        return (f"Found one place: {s['name_en'] or name} ({s['kind_en']}).", f"تم العثور على مكان واحد: {name} ({s['kind_ar']}).")
    if resolution == "ambiguous":
        return (f"{n} different places are called '{query}'. Please choose one.",
                f"يوجد {n} أماكن مختلفة باسم '{query}'. الرجاء اختيار واحد منها.")
    if resolution == "needs_confirmation":
        return ("No exact match. These places have a similar name; please confirm which one you mean.",
                "لا يوجد تطابق تام. هذه أماكن بأسماء مشابهة؛ الرجاء تأكيد المقصود.")
    return (f"{n} suggestions.", f"{n} اقتراحات.")


def search_places(query: str, kinds=None, governorate: str | None = None, mode: str = "search",
                  limit: int = 10, gazetteer_path=None) -> dict:
    q_echo = {"query": query, "kinds": kinds, "governorate": governorate, "mode": mode, "limit": limit}
    # ---- validation
    if not isinstance(query, str) or not query.strip():
        return error(TOOL, "invalid_input", "query must be a non-empty place name.",
                     "يجب كتابة اسم المكان.", query=q_echo)
    if len(query) > MAX_QUERY_LEN:
        return error(TOOL, "invalid_input", f"query is longer than {MAX_QUERY_LEN} characters.",
                     f"الاسم أطول من {MAX_QUERY_LEN} حرفًا.", query=q_echo)
    if mode not in ("search", "autocomplete"):
        return error(TOOL, "invalid_input", "mode must be 'search' or 'autocomplete'.",
                     "النمط يجب أن يكون search أو autocomplete.", query=q_echo)
    if isinstance(kinds, str):
        kinds = [kinds]
    if kinds is not None and (not kinds or any(k not in KINDS for k in kinds)):
        return error(TOOL, "invalid_input", f"kinds must be a list of {list(KINDS)}.",
                     "أنواع الأماكن غير صحيحة.", query=q_echo, details={"allowed": list(KINDS)})
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        return error(TOOL, "invalid_input", f"limit must be an integer from 1 to {MAX_LIMIT}.",
                     f"عدد النتائج يجب أن يكون بين 1 و{MAX_LIMIT}.", query=q_echo)
    try:
        ix = gz.load_index(gazetteer_path)
    except gz.GazetteerMissing as exc:
        return error(TOOL, "data_unavailable", str(exc), "قاعدة أسماء الأماكن غير متوفرة على هذا الجهاز.",
                     query=q_echo)
    # ---- optional governorate filter (must itself be an exact governorate name or pcode)
    adm2 = None
    if governorate:
        g = gz.search(ix, governorate, kinds=["governorate"], limit=3)
        hit = [m for m in g["matches"] if m["match_type"] == "exact"]
        if len(hit) != 1:
            return error(TOOL, "invalid_input", f"'{governorate}' is not a governorate name.",
                         f"'{governorate}' ليس اسم محافظة.", query=q_echo,
                         candidates=[m["place_id"] for m in g["matches"]])
        adm2 = ix.places.loc[hit[0]["place_id"], "adm2_pcode"]
    # ---- search
    r = gz.search(ix, query, kinds=kinds, adm2_pcode=adm2, limit=limit, prefix_only=(mode == "autocomplete"))
    if r["resolution"] == "not_found":
        return error(TOOL, "unknown_place",
                     f"No place called '{query}' was found in the local gazetteer (governorates, localities, "
                     "schools, GeoNames populated places). Check the spelling or try the Arabic/English name.",
                     f"لم يتم العثور على مكان باسم '{query}'. تأكد من الكتابة أو جرّب الاسم بالعربية أو الإنجليزية.",
                     query=q_echo, details={"query_normalized": r["query_normalized"]})
    recs, feats = [], []
    for m in r["matches"]:
        rec = place_record(ix.places.loc[m["place_id"]])
        rec["technical"].update(match_type=m["match_type"], score=m["score"], matched_name=m["matched_name"])
        rec["simple"]["certain"] = m["match_type"] == "exact"
        rec["simple"]["match_quality"] = m["match_quality"]
        recs.append(rec)
        f = _feature(rec, {"match_type": m["match_type"]})
        if f:
            feats.append(f)
    en, ar = _messages(r["resolution"], recs, query)
    warnings = []
    if any(x["simple"]["in_study_area"] is False for x in recs):
        warnings.append("some_results_outside_coverage")
    if any(x["technical"]["geometry_type"] == "unlocated" for x in recs):
        warnings.append("some_results_without_location")
    c = r["counts"]
    if c["truncated"]:                       # F09: only when results of the displayed kind were cut
        warnings.append("more_results_not_shown")
    meta = ix.meta or {}
    used = ({x["technical"]["source"] for x in recs}
            | {"geonames" for x in recs if str(x["technical"]["linked_to"] or "").startswith("gn:")}
            | {"pcbs_localities" for x in recs if str(x["technical"]["linked_to"] or "").startswith("pcbs:")}
            | {"osm" for x in recs if x["technical"]["name_ar_source"] == "osm"})
    snap = (meta.get("sources") or {}).get("geonames_snapshot")
    srcs = [source(k, f"snapshot {PureWindowsPath(snap).name}" if (k == "geonames" and snap) else None)
            for k in ("codab", "moe_schools", "geonames", "pcbs_localities", "osm") if k in used]
    limitations = ["named_points"] if any(x["technical"]["geometry_type"] != "polygon" for x in recs) else []
    return ok(TOOL, q_echo,
              {"resolution": r["resolution"], "message_en": en, "message_ar": ar,
               "results": [x["simple"] for x in recs], **{k: c[k] for k in (
                   "n_exact", "n_variant", "n_approximate", "n_candidates", "n_displayed", "truncated",
                   "n_not_displayed_lower_quality", "displayed_scope")}},
              {"query_normalized": r["query_normalized"], "results": [x["technical"] for x in recs],
               "gazetteer_built": meta.get("built_local"), "governorate_filter_pcode": adm2,
               "match_rule": "only an exact match can resolve a place on its own; variant, prefix, word and "
                             "fuzzy matches must be confirmed by the user",
               "count_rule": "exact = equal after normalisation; variant = same transliteration skeleton; "
                             "approximate = prefix, word or fuzzy; when a place is resolved or ambiguous only the "
                             "exact matches are displayed and the others are counted in "
                             "n_not_displayed_lower_quality; truncated = displayed kind cut by the limit"},
              units={"link_distance_m": "m", "x": "m (EPSG:28191)", "y": "m (EPSG:28191)",
                     "lat": "degrees (EPSG:4326)", "lon": "degrees (EPSG:4326)"},
              fields=["named_point", "governorate", "distance_m"],
              warnings=warnings, limitations=limitations, sources=srcs,
              geometry={"type": "FeatureCollection", "features": feats})
