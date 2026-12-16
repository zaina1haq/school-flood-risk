"""MCP Part B school tools: `school_profile`, `schools_in_area`, `aggregate` (Step 8.1 Part B, 15 Dec).

All three use the primary school layer (T6: Ministry of Education / UNICEF 2015, 323 schools, Nablus
Governorate) and the SAME validated functions as the screening table and the Part A tools:
`point_query.cell_report` = `src.schools.i1_values` + `neighbourhood_stats` + `src.screening.runoff_status`.

- school_profile   the two-part assessment card of decision T13 for ONE school: part 1 static flood
                   susceptibility (FHI value and class), part 2 modelled runoff for tomorrow's forecast or a
                   scenario (R, S, Ia, Q at the school cell; I2 at 250 / 500 m; runoff_status). The two parts
                   are shown side by side, never combined.
- schools_in_area  the schools whose point lies inside a study area (same area descriptors as the Part A
                   area tools), each with both parts; optional sorting by ONE stated forecast indicator (T14).
- aggregate        counts per group (FHI class, runoff status, directorate, authority, PCBS locality):
                   number of schools, schools per FHI class, schools per runoff status, and the mean / max Q at
                   the school cells. Counts and plain statistics only: no score, no ranking by risk.

T14 sorting: by Q at the school cell or an I2 statistic (Q_mean / Q_max / pct_runoff at 250 or 500 m),
largest first; ties by FHI value (higher first), then school_id. If no school has modelled runoff the
list is NOT sorted by that indicator (an order of zeros would imply an order of danger): the answer says so
and offers sort_by="fhi" as a separate, static ordering.
"""
from __future__ import annotations

import re

import numpy as np

from src import config
from mcp_server import areas as A
from mcp_server import data, vector_store
from mcp_server import gazetteer as gz
from mcp_server.responses import error, mm_display, mm_value, ok, source
from mcp_server.tools.point_query import (FHI_CLASS_TEXT, STATUS_SHORT, cell_report, rain_error,
                                          status_sentence)
from mcp_server.tools.study_area import area_summary, fail

RAIN_MODES = ("forecast", "scenario", "none")
SORT_KEYS = {               # T14: key -> (getter on a cell report, English label, Arabic label)
    "Q": (lambda r: r["Q_mm"], "runoff Q at the school's cell", "الجريان Q في خلية المدرسة"),
    "Q_mean_250": (lambda r: r["i2_250"]["Q_mean_mm"], "mean runoff within 250 m", "متوسط الجريان ضمن 250 م"),
    "Q_max_250": (lambda r: r["i2_250"]["Q_max_mm"], "largest runoff within 250 m", "أعلى جريان ضمن 250 م"),
    "pct_runoff_250": (lambda r: r["i2_250"]["pct_cells_with_runoff"], "% of cells with runoff within 250 m",
                       "نسبة الخلايا ذات الجريان ضمن 250 م"),
    "Q_mean_500": (lambda r: r["i2_500"]["Q_mean_mm"], "mean runoff within 500 m", "متوسط الجريان ضمن 500 م"),
    "Q_max_500": (lambda r: r["i2_500"]["Q_max_mm"], "largest runoff within 500 m", "أعلى جريان ضمن 500 م"),
    "pct_runoff_500": (lambda r: r["i2_500"]["pct_cells_with_runoff"], "% of cells with runoff within 500 m",
                       "نسبة الخلايا ذات الجريان ضمن 500 م"),
}
STATIC_SORT = "fhi"
GROUPS = {
    "fhi_class": ("flood susceptibility class (FHI)", "فئة القابلية للفيضان"),
    "runoff_status": ("runoff status (T13)", "حالة الجريان"),
    "directorate": ("education directorate", "مديرية التربية"),
    "authority": ("supervising authority (inferred from the school name, A5)", "الجهة المشرفة (مستنتجة من الاسم)"),
    "locality": ("PCBS locality (the polygon that contains the school point)", "التجمع السكاني (حسب حدود الإحصاء)"),
}
MAX_LIST = 323
SCHOOL_ID = re.compile(r"^NBL-\d{4}$", re.IGNORECASE)


def _arabic(s):
    return s if isinstance(s, str) and any("؀" <= c <= "ۿ" for c in s) else None


def _text(v):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v)


def _rain(rain_mode, scenario_mm, forecast_date, run_id, now, tool, q):
    """(ctx | None, error result | None) for the three rain modes."""
    if rain_mode not in RAIN_MODES:
        return None, error(tool, "invalid_input", f"rain_mode must be one of {list(RAIN_MODES)}.",
                           "نوع المطر غير صحيح.", query=q)
    if rain_mode == "none":
        if scenario_mm is not None or forecast_date or run_id:
            return None, error(tool, "invalid_input", "rain inputs are not used with rain_mode='none'.",
                               "لا تُستخدم مدخلات المطر مع rain_mode='none'.", query=q)
        return None, None
    ctx, err = data.rain_context(rain_mode, scenario_mm, forecast_date, run_id, now=now)
    return (None, rain_error(tool, err, q)) if err else (ctx, None)


def _pcbs_locality(school_id: str) -> dict | None:
    try:
        from src import pcbs
        r = pcbs.school_locality(school_id)
    except (OSError, ValueError, KeyError):
        return None
    if r.get("status") != "ok":
        return None
    return {"pcbs_code": r["loc_code"], "name_ar": r["name_ar"], "name_en": r["name_en"], "method": r["method"],
            "moe_locid": r["moe_locid"] or None}


def _static(row, g) -> dict:
    r, c = int(row["row"]), int(row["col"])
    f = g["FHI"][r, c] if r >= 0 else np.nan
    cls = int(g["FHI_class"][r, c]) if r >= 0 else 0
    return {"fhi": None if not np.isfinite(f) else round(float(f), config.FHI_DECIMALS), "fhi_class": cls,
            "class_en": FHI_CLASS_TEXT[cls][0], "class_ar": FHI_CLASS_TEXT[cls][1]}


def _identity(row) -> dict:
    return {"school_id": row["school_id"], "source_id": _text(row.get("source_id")),
            "name_ar": _arabic(row.get("name_ar")), "name_en": _text(row.get("name_en")),
            "authority": _text(row.get("authority_inferred")), "directorate": _text(row.get("directorate")),
            "moe_locality": _text(row.get("locality_name"))}


def _runoff_part(rep: dict) -> dict:
    en, ar = status_sentence(rep)
    return {"status": rep["runoff_status"], "status_en": STATUS_SHORT[rep["runoff_status"]][0],
            "status_ar": STATUS_SHORT[rep["runoff_status"]][1], "explanation_en": en, "explanation_ar": ar,
            "rain_mm": None if rep["R_mm"] is None else round(rep["R_mm"], 3),
            "soil_holds_first_mm": None if rep["Ia_mm"] is None else round(rep["Ia_mm"], 3),
            "runoff_mm": mm_value(rep["Q_mm"]), "runoff_display": mm_display(rep["Q_mm"]),
            "runoff_display_ar": mm_display(rep["Q_mm"], "ar"),
            "within_250m": {"pct_cells_with_runoff": rep["i2_250"]["pct_cells_with_runoff"],
                            "mean_runoff_display": mm_display(rep["i2_250"]["Q_mean_mm"]),
                            "max_runoff_display": mm_display(rep["i2_250"]["Q_max_mm"]),
                            "coverage_status": rep["i2_250"]["coverage_status"]},
            "within_500m": {"pct_cells_with_runoff": rep["i2_500"]["pct_cells_with_runoff"],
                            "mean_runoff_display": mm_display(rep["i2_500"]["Q_mean_mm"]),
                            "max_runoff_display": mm_display(rep["i2_500"]["Q_max_mm"]),
                            "coverage_status": rep["i2_500"]["coverage_status"]}}


def _feature(row, props: dict) -> dict:
    lon, lat = A.to_wgs84(float(row.geometry.x), float(row.geometry.y))
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"role": "school", **props}}


def _lims(ctx) -> list:
    lims = ["schools_2015_nablus", "school_point", "static_vs_forecast", "not_validated", "cell_100m"]
    if ctx:
        lims += ["no_routing", "no_drainage", "dry_soil_S"] + ctx.limitations
    return lims


def _srcs(ctx) -> list:
    return [source("moe_schools"), source("fhi")] + ([source("S")] + ctx.sources if ctx else [])


UNITS = {"fhi": "index (no unit)", "fhi_class": "class 1-5", "R_mm": "mm per local day", "S_mm": "mm", "Ia_mm": "mm",
         "Q_mm": "mm", "Q_mean_mm": "mm", "Q_max_mm": "mm", "pct_cells_with_runoff": "% of valid cells",
         "coverage_pct": "% of window cells"}


# ---------------------------------------------------------------------------------------------------
def find_school(school) -> int:
    """Index (in data.schools()) of ONE school given by school_id (NBL-1145), place_id (sch:<MoE code>), MoE code
    or name (Arabic / English, through the gazetteer). Raises AreaError."""
    s = data.schools()
    if not isinstance(school, str) or not school.strip() or len(school) > 100:
        raise A.AreaError("invalid_input", "school must be a school id (e.g. NBL-1145), a place_id (sch:...) or a "
                          "school name (max 100 characters).", "حدّد المدرسة برمزها أو اسمها.")
    key = school.strip()
    if SCHOOL_ID.match(key):
        hit = np.nonzero(s["school_id"].str.upper().to_numpy() == key.upper())[0]
        if not len(hit):
            raise A.AreaError("unknown_place", f"No school {key} in the school layer (NBL-1001 ... NBL-1323).",
                              f"لا توجد مدرسة بالرمز {key}.")
        return int(hit[0])
    code = key[4:] if key.lower().startswith("sch:") else (key if key.isdigit() else None)
    if code is None:
        from mcp_server.tools.search_places import search_places
        r = search_places(key, kinds=["school"], limit=10)
        if not r["ok"]:
            e = r["error"]
            raise A.AreaError(e["code"], e["message_en"], e["message_ar"], details=e.get("details"))
        sp = r["simple"]
        if sp["resolution"] != "resolved":
            raise A.AreaError("ambiguous_place", sp["message_en"], sp["message_ar"], candidates=sp["results"],
                              details={"resolution": sp["resolution"]})
        code = sp["results"][0]["place_id"][4:]
    hit = np.nonzero(s["source_id"].astype(str).to_numpy() == code)[0]
    if len(hit):
        return int(hit[0])
    try:
        known = gz.get_place(gz.load_index(), f"sch:{code}") is not None
    except gz.GazetteerMissing:
        known = False
    if known:
        raise A.AreaError("outside_coverage", f"School {code} is in the Ministry list, but outside the screening school "
                          "layer (Nablus Governorate, 323 schools).",
                          "المدرسة موجودة في قائمة الوزارة لكنها خارج طبقة مدارس الفحص (محافظة نابلس فقط).",
                          details={"place_id": f"sch:{code}"})
    raise A.AreaError("unknown_place", f"No school with code {code}.", f"لا توجد مدرسة بالرمز {code}.")


def school_profile(school: str, rain_mode: str = "forecast", scenario_mm=None, forecast_date=None, run_id=None,
                   now=None) -> dict:
    tool = "school_profile"
    q = {"school": school, "rain_mode": rain_mode, "scenario_mm": scenario_mm, "forecast_date": forecast_date,
         "run_id": run_id}
    try:
        i = find_school(school)
    except A.AreaError as e:
        return fail(tool, e, q)
    ctx, err = _rain(rain_mode, scenario_mm, forecast_date, run_id, now, tool, q)
    if err:
        return err
    s = data.schools()
    row = s.iloc[i]
    g = data.static_grids()
    static = _static(row, g)
    rep = cell_report(int(row["row"]), int(row["col"]), ctx)[0] if ctx and int(row["row"]) >= 0 else None
    loc = _pcbs_locality(row["school_id"])
    warnings = list(ctx.warnings) if ctx else []
    if loc is None:
        warnings.append("pcbs_locality_unavailable")
    if rep and rep["data_status"] != "ok":
        warnings.append("partial_nodata")
    ident = _identity(row)
    simple = {**ident, "pcbs_locality": loc, "governorate_en": "Nablus", "governorate_ar": "نابلس",
              "rain_source": ctx.simple if ctx else None,
              "part1_static_susceptibility": {**static,
                  "meaning_en": "How susceptible the school's 100 m cell is to flooding in general (relative class, "
                                "1 = very low, 5 = very high). It does not say that a flood will happen on a given day.",
                  "meaning_ar": "مدى قابلية خلية المدرسة (100 م) للفيضان بشكل عام (فئة نسبية من 1 منخفضة جدًا إلى 5 "
                                "مرتفعة جدًا). لا تعني أن فيضانًا سيحدث في يوم محدد."},
              "part2_modelled_runoff": _runoff_part(rep) if rep else None,
              "shown_separately_en": "Part 1 and part 2 are shown side by side and never combined into one score.",
              "shown_separately_ar": "يُعرض الجزآن جنبًا إلى جنب ولا يُدمجان في رقم واحد."}
    if rep is None and ctx is None:
        simple["part2_note_en"] = "No rain was requested (rain_mode='none'): only part 1 is given."
        simple["part2_note_ar"] = "لم يُطلب مطر: يُعرض الجزء الأول فقط."
    technical = {**ident, "x": float(row.geometry.x), "y": float(row.geometry.y), "row": int(row["row"]),
                 "col": int(row["col"]), "pcbs_locality": loc, "cell_report": rep, "static": static,
                 "rain": ctx.technical if ctx else None,
                 "assessment_rule": "T13: two parts side by side; runoff_status: NoData -> insufficient_data; Q > 0 at "
                                    "the school cell -> runoff_at_school; 500 m coverage insufficient -> insufficient_data; "
                                    "any Q > 0 within 500 m -> runoff_nearby; else no_modelled_runoff"}
    srcs = _srcs(ctx) + ([source("pcbs_localities")] if loc else [])
    return ok(tool, q, simple, technical, units=UNITS,
              fields=["fhi", "fhi_class", "S_mm", "Ia_mm", "R_mm", "Q_mm", "runoff_status", "neighbourhood", "coverage", "cell"],
              warnings=warnings, limitations=_lims(ctx), sources=srcs,
              geometry={"type": "FeatureCollection", "features": [_feature(row, {
                  "school_id": row["school_id"], "fhi_class": static["fhi_class"],
                  "runoff_status": rep["runoff_status"] if rep else None})]})


# ---------------------------------------------------------------------------------------------------
def schools_inside(a: A.Area) -> tuple[np.ndarray, dict | None]:
    """(indexes in data.schools() of the schools inside the area, which store selected them). Rule (stated in every
    answer): circle -> straight-line distance from the centre <= radius; governorate / polygon -> the school point lies
    in or on the polygon; whole study area -> the school's cell is in the study area (a raster rule: no vector store)."""
    if a.kind == "circle":
        sel, _, store = vector_store.schools_within(*a.centre_xy, a.radius_m)
        return np.sort(sel), store
    if a.geom is not None:
        return vector_store.schools_covered(a.geom, a.descriptor["pcode"] if a.kind == "governorate" else None)
    s = data.schools()
    r, c = s["row"].to_numpy(), s["col"].to_numpy()
    inside = (r >= 0) & (c >= 0)
    keep = np.zeros(len(s), dtype=bool)
    keep[inside] = a.mask[r[inside], c[inside]]
    return np.nonzero(keep)[0], None


INCLUSION_RULE = ("circle: straight-line distance from the centre to the school's MoE point <= radius; governorate or "
                  "drawn polygon: the school's MoE point lies inside or on the polygon; whole study area: the school's "
                  "100 m cell is in the study area")


def _counts(classes, statuses):
    out = {"n_schools": len(classes),
           "by_fhi_class": {FHI_CLASS_TEXT[c][0]: sum(1 for x in classes if x == c) for c in range(1, 6)}}
    nod = sum(1 for x in classes if x == 0)
    if nod:
        out["fhi_no_data"] = nod
    if statuses is not None:
        out["by_runoff_status"] = {st: sum(1 for x in statuses if x == st) for st in STATUS_SHORT}
    return out


def schools_in_area(area: dict, rain_mode: str = "forecast", scenario_mm=None, forecast_date=None, run_id=None,
                    sort_by: str | None = None, limit: int = 50, now=None) -> dict:
    tool = "schools_in_area"
    q = {"area": area, "rain_mode": rain_mode, "scenario_mm": scenario_mm, "forecast_date": forecast_date,
         "run_id": run_id, "sort_by": sort_by, "limit": limit}
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIST:
        return error(tool, "invalid_input", f"limit must be an integer from 1 to {MAX_LIST}.",
                     f"عدد النتائج يجب أن يكون بين 1 و{MAX_LIST}.", query=q)
    if sort_by is not None and sort_by not in SORT_KEYS and sort_by != STATIC_SORT:
        return error(tool, "invalid_input", f"sort_by must be one of {list(SORT_KEYS) + [STATIC_SORT]} or empty.",
                     "معيار الترتيب غير معروف.", query=q, details={"allowed": list(SORT_KEYS) + [STATIC_SORT]})
    if sort_by in SORT_KEYS and rain_mode == "none":
        return error(tool, "invalid_input", f"sort_by='{sort_by}' is a runoff indicator and needs rain "
                     "(rain_mode 'forecast' or 'scenario').", "الترتيب حسب الجريان يحتاج مطرًا.", query=q)
    try:
        a = A.resolve(area)
    except A.AreaError as e:
        return fail(tool, e, q)
    ctx, err = _rain(rain_mode, scenario_mm, forecast_date, run_id, now, tool, q)
    if err:
        return err
    sel, store = schools_inside(a)
    cov = A.coverage(a, "any")
    simple_area, _ = area_summary(a, cov)
    in_nablus = any(g["pcode"] == config.NABLUS_ADM2_PCODE for g in cov["governorates"])
    if len(sel) == 0:
        en = f"No school of the Ministry list (2015) lies in {a.label_en}."
        ar = f"لا توجد مدرسة من قائمة الوزارة (2015) في {a.label_ar}."
        if not in_nablus:
            en += " Note: the school layer covers Nablus Governorate only."
            ar += " ملاحظة: طبقة المدارس تغطي محافظة نابلس فقط."
        return error(tool, "no_results", en, ar, query=q, details={"in_school_layer_coverage": in_nablus, "school_selection": store})
    s = data.schools()
    g = data.static_grids()
    reps = cell_report(s["row"].to_numpy()[sel], s["col"].to_numpy()[sel], ctx) if ctx else None
    statics = [_static(s.iloc[i], g) for i in sel]
    order = list(range(len(sel)))
    warnings = (list(ctx.warnings) if ctx else []) + ([] if in_nablus else ["outside_school_layer_coverage"]) + vector_store.warnings(store)
    sort_info = None
    if sort_by in SORT_KEYS:
        get, en_l, ar_l = SORT_KEYS[sort_by]
        vals = [get(r) for r in reps]
        if not any(v is not None and v > 0 for v in vals):
            sort_info = {"applied": False, "criterion": sort_by,
                         "message_en": f"No school here has modelled runoff ({en_l} is 0 or unknown for all), so the "
                                       "list is not sorted by it: an order of zeros would suggest an order of danger. "
                                       "A separate, static ordering by flood susceptibility is available with sort_by='fhi'.",
                         "message_ar": "لا توجد مدرسة هنا بجريان محسوب، لذلك لم تُرتّب القائمة حسبه. يمكن ترتيبها ترتيبًا "
                                       "ثابتًا حسب القابلية للفيضان باستخدام sort_by='fhi'.",
                         "offer": STATIC_SORT}
            warnings.append("sort_not_applied_no_runoff")
        else:
            order.sort(key=lambda k: (-(vals[k] if vals[k] is not None else -np.inf),
                                      -(statics[k]["fhi"] if statics[k]["fhi"] is not None else -np.inf),
                                      s.iloc[sel[k]]["school_id"]))
            sort_info = {"applied": True, "criterion": sort_by, "criterion_en": en_l, "criterion_ar": ar_l,
                         "direction": "largest first; ties by FHI value (higher first), then school_id; unknown last",
                         "message_en": f"Sorted by {en_l}, largest first. This is a relative order of the modelled "
                                       "values, not a risk ranking.",
                         "message_ar": f"مرتبة حسب {ar_l}، الأكبر أولًا. هذا ترتيب نسبي للقيم المحسوبة وليس تصنيفًا للخطر."}
    elif sort_by == STATIC_SORT:
        order.sort(key=lambda k: (-(statics[k]["fhi"] if statics[k]["fhi"] is not None else -np.inf),
                                  s.iloc[sel[k]]["school_id"]))
        sort_info = {"applied": True, "criterion": "fhi", "static": True,
                     "message_en": "Sorted by FHI value (static susceptibility), highest first. It does not describe "
                                   "tomorrow's conditions.",
                     "message_ar": "مرتبة حسب قيمة مؤشر القابلية (ثابت)، الأعلى أولًا. لا تصف ظروف الغد."}
    else:
        order.sort(key=lambda k: s.iloc[sel[k]]["school_id"])
    shown = order[:limit]
    results, tech, feats = [], [], []
    for k in shown:
        row = s.iloc[sel[k]]
        item = {**{f: v for f, v in _identity(row).items() if f != "source_id"}, "static_susceptibility": statics[k]}
        t = {"school_id": row["school_id"], "source_id": _text(row.get("source_id")), "x": float(row.geometry.x),
             "y": float(row.geometry.y), "static": statics[k]}
        if reps:
            rep = reps[k]
            item["modelled_runoff"] = {"status": rep["runoff_status"], "status_en": STATUS_SHORT[rep["runoff_status"]][0],
                                       "status_ar": STATUS_SHORT[rep["runoff_status"]][1],
                                       "runoff_mm": mm_value(rep["Q_mm"]), "runoff_display": mm_display(rep["Q_mm"]),
                                       "pct_cells_with_runoff_within_500m": rep["i2_500"]["pct_cells_with_runoff"]}
            if sort_info and sort_info.get("applied") and sort_by in SORT_KEYS:
                item["sort_value"] = SORT_KEYS[sort_by][0](rep)
            t["cell_report"] = rep
        results.append(item)
        tech.append(t)
        feats.append(_feature(row, {"school_id": row["school_id"], "fhi_class": statics[k]["fhi_class"],
                                    "runoff_status": reps[k]["runoff_status"] if reps else None}))
    truncated = len(sel) > len(shown)
    if truncated:
        warnings.append("more_results_not_shown")
    group = {"schools_found": int(len(sel)), "schools_shown": len(shown), "truncated": truncated,
             "all_results_summary": {"scope": f"all {len(sel)} school(s) in the area",
                                     **_counts([x["fhi_class"] for x in statics],
                                               [r["runoff_status"] for r in reps] if reps else None)},
             "displayed_results_summary": {"scope": f"only the {len(shown)} school(s) listed",
                                           **_counts([statics[k]["fhi_class"] for k in shown],
                                                     [reps[k]["runoff_status"] for k in shown] if reps else None)}}
    simple = {"area_en": a.label_en, "area_ar": a.label_ar, "area_km2": simple_area.get("area_km2"),
              "rain_source": ctx.simple if ctx else None, "sorting": sort_info, "group": group, "schools": results,
              "message_en": f"{len(sel)} school(s) of the Ministry list (2015) in {a.label_en}"
                            + (f"; {len(shown)} listed." if truncated else "."),
              "message_ar": f"{len(sel)} مدرسة من قائمة الوزارة (2015) في {a.label_ar}"
                            + (f"؛ تُعرض {len(shown)} منها." if truncated else ".")}
    technical = {"inclusion_rule": INCLUSION_RULE, "school_selection": store, "area": {"kind": a.kind, "descriptor": a.descriptor},
                 "schools": tech, "rain": ctx.technical if ctx else None, "sort_keys": list(SORT_KEYS) + [STATIC_SORT]}
    area_feat = A.display_geometry(a, {"role": "area"})
    return ok(tool, {**q, "area_normalized": a.descriptor}, simple, technical, units=UNITS,
              fields=["fhi", "fhi_class", "Q_mm", "runoff_status", "neighbourhood"],
              warnings=warnings, limitations=_lims(ctx), sources=_srcs(ctx),
              geometry={"type": "FeatureCollection", "features": ([area_feat] if area_feat else []) + feats})


# ---------------------------------------------------------------------------------------------------
def aggregate(group_by: str, area: dict | None = None, rain_mode: str = "forecast", scenario_mm=None,
              forecast_date=None, run_id=None, now=None) -> dict:
    tool = "aggregate"
    q = {"group_by": group_by, "area": area, "rain_mode": rain_mode, "scenario_mm": scenario_mm,
         "forecast_date": forecast_date, "run_id": run_id}
    if group_by not in GROUPS:
        return error(tool, "invalid_input", f"group_by must be one of {list(GROUPS)}.", "معيار التجميع غير معروف.",
                     query=q, details={"allowed": list(GROUPS)})
    if group_by == "runoff_status" and rain_mode == "none":
        return error(tool, "invalid_input", "group_by='runoff_status' needs rain (rain_mode 'forecast' or 'scenario').",
                     "التجميع حسب حالة الجريان يحتاج مطرًا.", query=q)
    a = None
    if area is not None:
        try:
            a = A.resolve(area)
        except A.AreaError as e:
            return fail(tool, e, q)
    ctx, err = _rain(rain_mode, scenario_mm, forecast_date, run_id, now, tool, q)
    if err:
        return err
    s = data.schools()
    sel, store = schools_inside(a) if a is not None else (np.arange(len(s)), None)
    if len(sel) == 0:
        return error(tool, "no_results", f"No school of the Ministry list (2015) lies in {a.label_en}.",
                     f"لا توجد مدرسة من قائمة الوزارة (2015) في {a.label_ar}.", query=q)
    g = data.static_grids()
    reps = cell_report(s["row"].to_numpy()[sel], s["col"].to_numpy()[sel], ctx) if ctx else None
    warnings = (list(ctx.warnings) if ctx else []) + vector_store.warnings(store)
    keys, labels = [], {}
    for k, i in enumerate(sel):
        row = s.iloc[i]
        if group_by == "fhi_class":
            st = _static(row, g)
            key, en, ar = st["fhi_class"], st["class_en"], st["class_ar"]
        elif group_by == "runoff_status":
            key = reps[k]["runoff_status"]
            en, ar = STATUS_SHORT[key]
        elif group_by == "locality":
            loc = _pcbs_locality(row["school_id"])
            key = loc["pcbs_code"] if loc else "unknown"
            en, ar = (loc["name_en"], loc["name_ar"]) if loc else ("Unknown (PCBS locality data unavailable)", "غير معروف")
        else:
            col = "directorate" if group_by == "directorate" else "authority_inferred"
            key = _text(row.get(col)) or "unknown"
            en = ar = key
        keys.append(key)
        labels[key] = (en, ar)
    if group_by == "locality" and "unknown" in labels:
        warnings.append("pcbs_locality_unavailable")
    groups = []
    order = sorted(labels, key=lambda x: (str(type(x)), x)) if group_by != "runoff_status" else \
        [x for x in STATUS_SHORT if x in labels]
    for key in order:
        idx = [k for k, kk in enumerate(keys) if kk == key]
        classes = [_static(s.iloc[sel[k]], g)["fhi_class"] for k in idx]
        item = {"group": key, "label_en": labels[key][0], "label_ar": labels[key][1],
                **_counts(classes, [reps[k]["runoff_status"] for k in idx] if reps else None)}
        if reps:
            qv = np.array([reps[k]["Q_mm"] for k in idx if reps[k]["Q_mm"] is not None], dtype=float)
            item["schools_with_q_data"] = int(len(qv))
            item["schools_with_runoff_at_cell"] = int((qv > 0).sum())
            item["mean_runoff_at_school_mm"] = mm_value(qv.mean()) if len(qv) else None
            item["mean_runoff_at_school_display"] = mm_display(qv.mean()) if len(qv) else None
            item["max_runoff_at_school_mm"] = mm_value(qv.max()) if len(qv) else None
            item["max_runoff_at_school_display"] = mm_display(qv.max()) if len(qv) else None
            item["mean_runoff_at_school_mm_exact"] = float(qv.mean()) if len(qv) else None
        item["school_ids"] = [s.iloc[sel[k]]["school_id"] for k in idx]
        groups.append(item)
    simple = {"group_by": group_by, "group_by_en": GROUPS[group_by][0], "group_by_ar": GROUPS[group_by][1],
              "scope_en": a.label_en if a else "all 323 schools of the school layer (Nablus Governorate)",
              "scope_ar": a.label_ar if a else "كل مدارس الطبقة (323، محافظة نابلس)",
              "n_schools": int(len(sel)), "n_groups": len(groups), "rain_source": ctx.simple if ctx else None,
              "groups": [{k: v for k, v in gr.items() if k not in ("school_ids", "mean_runoff_at_school_mm_exact")}
                         for gr in groups],
              "note_en": "Counts and plain statistics per group only: no score and no ranking by risk. The mean runoff is "
                         "over the school cells with data in the group.",
              "note_ar": "أعداد وإحصاءات بسيطة لكل مجموعة فقط: لا درجة ولا ترتيب حسب الخطر."}
    technical = {"school_selection": store, "groups": groups, "inclusion_rule": INCLUSION_RULE if a else "all schools of the layer",
                 "locality_rule": "PCBS locality = the PCBS polygon that contains the school point "
                                  "(data/processed/pcbs/school_locality_nablus.csv, column method)"
                                  if group_by == "locality" else None,
                 "rain": ctx.technical if ctx else None}
    srcs = _srcs(ctx)
    if group_by == "locality":
        srcs.append(source("pcbs_localities"))
    return ok(tool, q, simple, technical,
              units={"mean_runoff_at_school_mm": "mm", "max_runoff_at_school_mm": "mm", "n_schools": "schools"},
              fields=["fhi_class", "runoff_status", "Q_mm"], warnings=warnings, limitations=_lims(ctx), sources=srcs)
