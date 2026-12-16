"""Tool `schools_near`: schools within a given distance of a place, nearest first, each with its
flood susceptibility class (I1) and modelled runoff (I1 + I2 + T13 status), plus group counts.

- Schools = the primary MoE 2015 layer (T6): 323 schools, Nablus Governorate only.
- The distance must be given (never assumed). It is the straight-line distance between the query
  point and the school's MoE point, in EPSG:28191 metres.
- The school values come from the validated Step 5.1 functions through `point_query.cell_report`,
  so they equal the screening table.
- Group counts are counts only (how many schools per status / class): no score, no ranking by risk.

15 Dec corrections:
- F06: the counts are given twice, each with its scope: `all_results_summary` (every school found
  within the distance) and `displayed_results_summary` (only the schools listed, nearest first).
  The values of every found school are computed, not only of the listed ones.
- F07: runoff in simple outputs uses the '< 0.001 mm' display; technical values are exact.
- F10.11: `distance_basis` says what the distance is measured between (query point and the school's
  MoE point), while the school's values come from the 100 m cell that contains that point.
"""
from __future__ import annotations

import numpy as np

from src import config
from mcp_server import areas as A
from mcp_server import data, vector_store
from mcp_server.responses import error, mm_display, mm_value, ok, source
from src.grid import cell_of
from mcp_server.tools.point_query import (FHI_CLASS_TEXT, STATUS_SHORT, cell_report, governorate_of_cell,
                                          rain_error, resolve_location)
from mcp_server.tools.study_area import fail

TOOL = "schools_near"
MAX_LIMIT = 100
RAIN_MODES = ("forecast", "scenario", "none")
DISTANCE_BASIS = "query_point_to_school_point"
DISTANCE_BASIS_TEXT = ("straight-line distance from the query point to the school's MoE point (EPSG:28191 metres); "
                       "the school's values (FHI class, R, Q, runoff status) are those of the 100 m cell that contains "
                       "the school point, and its 250 m / 500 m neighbourhoods are centred on that cell's centre (A3)")


def _arabic(s):
    return s if isinstance(s, str) and any("؀" <= c <= "ۿ" for c in s) else None


def schools_near(location: dict, radius_m=None, rain_mode: str = "forecast", scenario_mm=None,
                 forecast_date=None, run_id=None, limit: int = 20, now=None) -> dict:
    q = {"location": location, "radius_m": radius_m, "rain_mode": rain_mode, "scenario_mm": scenario_mm,
         "forecast_date": forecast_date, "run_id": run_id, "limit": limit}
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        return error(TOOL, "invalid_input", f"limit must be an integer from 1 to {MAX_LIMIT}.",
                     f"عدد النتائج يجب أن يكون بين 1 و{MAX_LIMIT}.", query=q)
    if rain_mode not in RAIN_MODES:
        return error(TOOL, "invalid_input", f"rain_mode must be one of {list(RAIN_MODES)}.",
                     "نوع المطر غير صحيح.", query=q)
    try:
        loc = resolve_location(location)
        r = A.check_radius(radius_m, loc["label_en"], loc["label_ar"])
    except A.AreaError as e:
        return fail(TOOL, e, q)
    ctx = None
    if rain_mode == "none":
        if scenario_mm is not None or forecast_date or run_id:
            return error(TOOL, "invalid_input", "rain inputs are not used with rain_mode='none'.",
                         "لا تُستخدم مدخلات المطر مع rain_mode='none'.", query=q)
    else:
        ctx, err = data.rain_context(rain_mode, scenario_mm, forecast_date, run_id, now=now)
        if err:
            return rain_error(TOOL, err, q)
    s = data.schools()
    sel, dist, store = vector_store.schools_within(loc["x"], loc["y"], r)      # nearest first; files or PostGIS, same rule
    row_q, col_q = (int(v) for v in cell_of(loc["x"], loc["y"]))
    in_nablus = row_q >= 0 and governorate_of_cell(row_q, col_q)["pcode"] == config.NABLUS_ADM2_PCODE
    warnings = ([] if in_nablus else ["outside_school_layer_coverage"]) + vector_store.warnings(store)
    if len(sel) == 0:
        en = f"No school of the Ministry list (2015) lies within {r:g} m of {loc['label_en']}."
        ar = f"لا توجد مدرسة من قائمة الوزارة (2015) ضمن {r:g} م من {loc['label_ar']}."
        if not in_nablus:
            en += " Note: the school layer covers Nablus Governorate only."
            ar += " ملاحظة: طبقة المدارس تغطي محافظة نابلس فقط."
        return error(TOOL, "no_results", en, ar, query=q,
                     details={"radius_m": r, "in_school_layer_coverage": in_nablus, "school_selection": store})
    shown = sel[:limit]
    # F06: the values of EVERY found school (not only the listed ones), so that the all-results
    # summary is computed from the same validated functions as the listed rows.
    all_reps = cell_report(s["row"].to_numpy()[sel], s["col"].to_numpy()[sel], ctx) if ctx else None
    reps = all_reps[:len(shown)] if all_reps else None
    g = data.static_grids()
    all_classes = [int(g["FHI_class"][s.iloc[i]["row"], s.iloc[i]["col"]]) if s.iloc[i]["row"] >= 0 else 0 for i in sel]
    results, tech, feats = [], [], []
    for k, i in enumerate(shown):
        row = s.iloc[i]
        cls = int(g["FHI_class"][row["row"], row["col"]]) if row["row"] >= 0 else 0
        item = {"school_id": row["school_id"], "name_ar": _arabic(row.get("name_ar")),
                "name_en": row.get("name_en"), "locality": row.get("locality_name"),
                "directorate": row.get("directorate"), "authority": row.get("authority_inferred"),
                "distance_m": round(float(dist[k]), 1), "distance_basis": DISTANCE_BASIS,
                "fhi_class": cls, "class_en": FHI_CLASS_TEXT[cls][0], "class_ar": FHI_CLASS_TEXT[cls][1]}
        t = {"school_id": row["school_id"], "source_id": row.get("source_id"), "distance_m": float(dist[k]),
             "x": float(row.geometry.x),
             "y": float(row.geometry.y), "row": int(row["row"]), "col": int(row["col"])}
        if reps:
            rep = reps[k]
            item.update(runoff_status=rep["runoff_status"], status_en=STATUS_SHORT[rep["runoff_status"]][0],
                        status_ar=STATUS_SHORT[rep["runoff_status"]][1],
                        rain_mm=None if rep["R_mm"] is None else round(rep["R_mm"], 3),
                        runoff_mm=mm_value(rep["Q_mm"]), runoff_display=mm_display(rep["Q_mm"]),
                        pct_cells_with_runoff_within_500m=rep["i2_500"]["pct_cells_with_runoff"])
            t.update(rep)
        else:
            t["fhi"] = round(float(g["FHI"][row["row"], row["col"]]), 2) if np.isfinite(g["FHI"][row["row"], row["col"]]) else None
        results.append(item)
        tech.append(t)
        lon, lat = A.to_wgs84(t["x"], t["y"])
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                      "properties": {"role": "school", **{k2: item.get(k2) for k2 in (
                          "school_id", "name_ar", "name_en", "distance_m", "fhi_class", "runoff_status")}}})
    def counts(classes, statuses, scope_en, scope_ar):
        out = {"scope": scope_en, "scope_ar": scope_ar, "n_schools": len(classes),
               "by_fhi_class": {FHI_CLASS_TEXT[c][0]: sum(1 for x in classes if x == c) for c in range(1, 6)}}
        nod = sum(1 for x in classes if x == 0)
        if nod:
            out["fhi_no_data"] = nod
        if statuses is not None:
            out["by_runoff_status"] = {st: sum(1 for x in statuses if x == st) for st in STATUS_SHORT}
        return out

    truncated = len(sel) > len(shown)
    group = {"schools_found": int(len(sel)), "schools_shown": int(len(shown)), "truncated": truncated,
             "all_results_summary": counts(all_classes, [x["runoff_status"] for x in all_reps] if all_reps else None,
                                           f"all {len(sel)} school(s) found within {r:g} m",
                                           f"كل المدارس الموجودة ضمن {r:g} م ({len(sel)})"),
             "displayed_results_summary": counts([x["fhi_class"] for x in results],
                                                 [x["runoff_status"] for x in results] if reps else None,
                                                 f"only the {len(shown)} school(s) listed below (nearest first)",
                                                 f"المدارس المعروضة أدناه فقط ({len(shown)})، الأقرب أولًا")}
    if truncated:
        warnings.append("more_results_not_shown")
    qlon, qlat = A.to_wgs84(loc["x"], loc["y"])
    from shapely.geometry import Point
    circle = A._reproject(Point(loc["x"], loc["y"]).buffer(r, 64), False)
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [qlon, qlat]},
              "properties": {"role": "query_point", "label_en": loc["label_en"], "label_ar": loc["label_ar"]}},
             {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [list(map(list, circle.exterior.coords))]},
              "properties": {"role": "search_circle", "radius_m": r, "display_only": True}}] + feats
    simple = {"place_en": loc["label_en"], "place_ar": loc["label_ar"], "radius_m": r,
              "rain_source": ctx.simple if ctx else None, "group": group, "schools": results,
              "message_en": f"{len(sel)} school(s) of the Ministry list (2015) within {r:g} m of {loc['label_en']}"
                            + (f"; the {len(shown)} nearest are listed." if truncated else "."),
              "message_ar": f"{len(sel)} مدرسة من قائمة الوزارة (2015) ضمن {r:g} م من {loc['label_ar']}"
                            + (f"؛ تُعرض أقرب {len(shown)} منها." if truncated else ".")}
    technical = {"query_x": loc["x"], "query_y": loc["y"], "distance_rule": "straight line between the query point and "
                 "the school's MoE point, EPSG:28191 metres; a school is included when distance <= radius_m",
                 "distance_basis": DISTANCE_BASIS, "distance_basis_text": DISTANCE_BASIS_TEXT, "school_selection": store,
                 "schools": tech, "rain": ctx.technical if ctx else None,
                 "place": loc["place"]["technical"] if loc["place"] else None}
    lims = ["schools_2015_nablus", "school_point", "static_vs_forecast", "not_validated", "cell_100m"]
    if ctx:
        lims += ["no_routing", "no_drainage", "dry_soil_S"] + ctx.limitations
    if loc["place"] and loc["kind"] != "school":
        lims.append("named_points")
    srcs = [source("moe_schools"), source("fhi")] + ([source("S")] + ctx.sources if ctx else [])
    return ok(TOOL, {**q, "location_normalized": loc["normalized"]}, simple, technical,
              units={"radius_m": "m", "distance_m": "m (straight line, EPSG:28191)", "rain_mm": "mm", "runoff_mm": "mm",
                     "pct_cells_with_runoff_within_500m": "% of valid cells", "x": "m (EPSG:28191)", "y": "m (EPSG:28191)"},
              fields=["distance_m", "fhi_class", "runoff_status", "Q_mm", "R_mm", "neighbourhood"],
              warnings=warnings + (ctx.warnings if ctx else []), limitations=lims, sources=srcs,
              geometry={"type": "FeatureCollection", "features": feats})
