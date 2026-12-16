"""Tools `runoff_scenario` and `area_by_class` (MCP Part A, step A5).

runoff_scenario  modelled runoff over an area for tomorrow's forecast or a hypothetical uniform
                 rain: how much of the area produces runoff, mean / max rain and runoff, volume.
                 Numbers come from the validated `src.runoff.runoff_summary` (Step 3).
area_by_class    how much of an area lies in each flood susceptibility (FHI) class (static).

Both can split their result into the part WITHIN and BEYOND a distance from schools (G1) and can
return map geometry (G2: runoff cells, or class polygons) within a size limit.
FHI classes and runoff are never combined (T10); no new threshold is introduced: the only
runoff boundary is Q > 0 (T13), and the FHI classes are the approved breaks (T2).

Coverage (F04, 15 Dec): area_by_class needs FHI only, runoff_scenario needs S (and R, Q) only;
each reports both layers' coverage. Denominators (F05): every percentage names its base: the cells
with data ('valid area') or all the area's cells ('whole area'). Cells without data are unknown,
never counted as "no runoff" or as any class. Runoff depths in simple outputs use the F07 display
('< 0.001 mm' for a positive value below the display precision); technical values are exact.
"""
from __future__ import annotations

import numpy as np

from src import config
from src.runoff import runoff_summary
from mcp_server import areas as A
from mcp_server import data, layers
from mcp_server.responses import error, mm_display, mm_value, ok, source
from mcp_server.tools.point_query import FHI_CLASS_TEXT, rain_error
from mcp_server.tools.study_area import area_sources, area_summary, fail

CELL_KM2 = config.CELL_SIZE ** 2 / 1e6
CELL_DUNUM = config.CELL_SIZE ** 2 / config.DUNUM_M2


def _prepare(area, school_distance_m, q, layer):
    """Resolve the area (+ G1 mask) with the coverage of `layer` ('fhi' or 'runoff', F04).

    Returns (area, cov, warnings, school_mask); raises AreaError."""
    a = A.resolve(area)
    cov = A.coverage(a, layer)
    warnings = A.require_coverage(a, cov)
    smask = None
    if school_distance_m is not None:
        d = layers.check_school_distance(school_distance_m)
        smask = layers.school_distance_mask(d)
        outside_nablus = cov["cells"] - sum(g["cells"] for g in cov["governorates"] if g["pcode"] == config.NABLUS_ADM2_PCODE)
        if outside_nablus > 0:
            warnings.append("schools_outside_nablus_not_in_layer")
    return a, cov, warnings, smask


def _g1_block(smask, d, en, ar):
    return {"school_distance_m": d, "rule_en": f"a cell is 'within' when its centre is within {d:g} m of the centre of a "
            "school's cell (any school; overlapping circles are counted once)",
            "rule_ar": f"تُحسب الخلية 'ضمن' المسافة إذا كان مركزها على بعد {d:g} م أو أقل من مركز خلية أي مدرسة "
                       "(تُحسب الخلايا المشتركة مرة واحدة)", "label_en": en, "label_ar": ar}


# ---------------------------------------------------------------------------------------
def runoff_scenario(area: dict, rain_mode: str = "forecast", scenario_mm=None, forecast_date=None, run_id=None,
                    school_distance_m=None, include_runoff_cells: bool = False, now=None) -> dict:
    tool = "runoff_scenario"
    q = {"area": area, "rain_mode": rain_mode, "scenario_mm": scenario_mm, "forecast_date": forecast_date,
         "run_id": run_id, "school_distance_m": school_distance_m, "include_runoff_cells": include_runoff_cells}
    if not isinstance(include_runoff_cells, bool):
        return error(tool, "invalid_input", "include_runoff_cells must be true or false.", "القيمة يجب أن تكون نعم أو لا.", query=q)
    try:
        a, cov, warnings, smask = _prepare(area, school_distance_m, q, "runoff")
    except A.AreaError as e:
        return fail(tool, e, q)
    ctx, err = data.rain_context(rain_mode, scenario_mm, forecast_date, run_id, now=now)
    if err:
        return rain_error(tool, err, q)
    S = data.static_grids()["S"]
    valid = a.mask & np.isfinite(ctx.Q) & np.isfinite(ctx.R) & np.isfinite(S)
    if not valid.any():
        return error(tool, "no_data", "No cell of this area has rain and runoff data.",
                     "لا توجد خلايا ببيانات مطر وجريان في هذه المنطقة.", query=q)

    study = A.layer_mask("any")

    def summary(mask):
        m = mask & valid
        if not m.any():
            return None
        s = runoff_summary(ctx.R, S, ctx.Q, m)
        n = int(mask.sum())                                   # all the (sub)area's cells
        outside = int((mask & ~study).sum())
        s["mean_Q_mm_exact"] = float(np.mean(ctx.Q[m]))
        s["max_Q_mm_exact"] = float(np.max(ctx.Q[m]))
        s["mean_R_mm_exact"] = float(np.mean(ctx.R[m]))
        s["area_cells"] = n
        s["nodata_cells"] = n - s["valid_cells"]
        s["nodata_cells_outside_study_area"] = outside
        s["nodata_cells_in_study_area"] = n - s["valid_cells"] - outside
        s["pct_of_area_with_data"] = round(100.0 * s["valid_cells"] / n, 2)
        s["pct_of_valid_area_with_runoff"] = s["pct_cells_with_runoff"]
        s["pct_of_whole_area_with_runoff"] = round(100.0 * s["cells_with_runoff"] / n, 2)
        s["area_with_runoff_km2"] = round(s["cells_with_runoff"] * CELL_KM2, 2)
        s["area_with_runoff_dunum"] = round(s["cells_with_runoff"] * CELL_DUNUM)
        s["valid_area_km2"] = round(s["valid_cells"] * CELL_KM2, 2)
        s["nodata_area_km2"] = round(s["nodata_cells"] * CELL_KM2, 2)
        return s

    def simple_part(s):
        return None if s is None else {
            "valid_area_km2": s["valid_area_km2"], "pct_of_area_with_data": s["pct_of_area_with_data"],
            "pct_of_valid_area_with_runoff": s["pct_of_valid_area_with_runoff"],
            "area_with_runoff_km2": s["area_with_runoff_km2"],
            "mean_runoff_mm": mm_value(s["mean_Q_mm_exact"]), "mean_runoff_display": mm_display(s["mean_Q_mm_exact"]),
            "runoff_volume_m3": s["runoff_volume_m3"]}

    whole = summary(a.mask)
    simple_area, tech_area = area_summary(a, cov)
    simple = {**simple_area, "rain_source": ctx.simple,
              "valid_area_km2": whole["valid_area_km2"], "nodata_area_km2": whole["nodata_area_km2"],
              "pct_of_area_with_data": whole["pct_of_area_with_data"],
              "pct_of_valid_area_with_runoff": whole["pct_of_valid_area_with_runoff"],
              "pct_of_whole_area_with_runoff": whole["pct_of_whole_area_with_runoff"],
              "area_with_runoff_km2": whole["area_with_runoff_km2"],
              "area_with_runoff_dunum": whole["area_with_runoff_dunum"],
              "mean_rain_mm": whole["mean_R_mm"],
              "mean_runoff_mm": mm_value(whole["mean_Q_mm_exact"]), "mean_runoff_display": mm_display(whole["mean_Q_mm_exact"]),
              "max_runoff_mm": mm_value(whole["max_Q_mm_exact"]), "max_runoff_display": mm_display(whole["max_Q_mm_exact"]),
              "runoff_volume_m3": whole["runoff_volume_m3"]}
    partial = whole["nodata_cells"] > 0
    gap_en = (f" Data cover {whole['pct_of_area_with_data']:g} % of the area; the other "
              f"{whole['nodata_area_km2']:g} km² have no data, so runoff there is unknown (not zero).") if partial else ""
    gap_ar = (f" تغطي البيانات {whole['pct_of_area_with_data']:g}٪ من المنطقة؛ أما الـ {whole['nodata_area_km2']:g} كم² "
              "الباقية فلا بيانات لها، فالجريان فيها غير معروف (وليس صفرًا).") if partial else ""
    if whole["cells_with_runoff"] == 0:
        simple["message_en"] = (f"No runoff is computed in any cell with data in {a.label_en}: the rain (at most "
                                f"{whole['max_R_mm']:g} mm) stays below what the soil holds first (the smallest Ia here is "
                                f"{whole['min_Ia_mm']:g} mm). This does not guarantee that no flooding can happen." + gap_en)
        simple["message_ar"] = (f"لا يُحسب جريان في أي خلية لها بيانات في {a.label_ar}: المطر (حتى {whole['max_R_mm']:g} مم) "
                                f"أقل مما تحجزه التربة أولًا (أقل قيمة هنا {whole['min_Ia_mm']:g} مم). هذا لا يضمن عدم حدوث فيضان."
                                + gap_ar)
    else:
        simple["message_en"] = (f"Runoff is computed on {whole['pct_of_valid_area_with_runoff']:g} % of the cells with data in "
                                f"{a.label_en} ({whole['area_with_runoff_km2']:g} km²); mean runoff over the cells with data "
                                f"{simple['mean_runoff_display']}, about {whole['runoff_volume_m3']:,} m³ of water in total." + gap_en)
        simple["message_ar"] = (f"يُحسب جريان على {whole['pct_of_valid_area_with_runoff']:g}٪ من الخلايا ذات البيانات في "
                                f"{a.label_ar} ({whole['area_with_runoff_km2']:g} كم²)؛ متوسط الجريان على الخلايا ذات البيانات "
                                f"{mm_display(whole['mean_Q_mm_exact'], 'ar')}، أي نحو {whole['runoff_volume_m3']:,} م³ من الماء."
                                + gap_ar)
    technical = {**tech_area, "rain": ctx.technical, "summary": whole,
                 "method": "Q = SCS-CN (Ia = 0.2 S) per 100 m cell; summary by src.runoff.runoff_summary over cells "
                           "with valid R, S and Q; volume = sum(Q mm) / 1000 x 10,000 m2"}
    lims = ["static_vs_forecast", "no_routing", "no_drainage", "dry_soil_S", "not_validated", "cell_100m"] + ctx.limitations
    if smask is not None:
        d = float(school_distance_m)
        within, beyond = summary(a.mask & smask), summary(a.mask & ~smask)
        simple["schools"] = {**_g1_block(smask, d, f"within {d:g} m of a school", f"ضمن {d:g} م من مدرسة"),
                             "within": simple_part(within), "beyond": simple_part(beyond)}
        technical["schools"] = {"within": within, "beyond": beyond, "school_layer": "MoE 2015 primary layer (323 schools, Nablus)"}
        lims += ["schools_2015_nablus", "school_point"]
    geometry = {"type": "FeatureCollection", "features": [f for f in [A.display_geometry(a, {"role": "area"})] if f]}
    if include_runoff_cells:
        try:
            feats = layers.cell_polygons((ctx.Q > 0).astype("int32"), valid)
        except layers.TooLarge as exc:
            return layers.too_large_error(tool, exc, q, "map of runoff cells", "خريطة خلايا الجريان")
        for f in feats:
            f["properties"] = {"role": "runoff_cells", "meaning_en": "cells where the model computes runoff (Q > 0)",
                               "meaning_ar": "خلايا يُحسب فيها جريان"}
        geometry["features"] += feats
    return ok(tool, {**q, "area_normalized": a.descriptor}, simple, technical,
              units={"area_km2": "km² (100 m cells)", "area_geometry_km2": "km² (exact shape)",
                     "valid_area_km2": "km² (cells with R, S and Q)", "nodata_area_km2": "km² (cells without data)",
                     "area_with_runoff_km2": "km²", "area_with_runoff_dunum": "dunum",
                     "pct_of_area_with_data": "% of all the area's cells",
                     "pct_of_valid_area_with_runoff": "% of the cells with data (valid area)",
                     "pct_of_whole_area_with_runoff": "% of all the area's cells (cells without data are unknown, not 0)",
                     "mean_rain_mm": "mm", "mean_runoff_mm": "mm (over the cells with data)",
                     "max_runoff_mm": "mm", "runoff_volume_m3": "m³", "school_distance_m": "m"},
              fields=["R_mm", "Q_mm", "Ia_mm", "runoff_volume_m3", "pct_of_valid_area", "area_km2", "cell", "scenario"],
              warnings=warnings + ctx.warnings, limitations=lims,
              sources=area_sources(a) + ctx.sources + ([source("moe_schools")] if smask is not None else []),
              geometry=geometry)


# ---------------------------------------------------------------------------------------
def area_by_class(area: dict, school_distance_m=None, include_geometry: bool = False) -> dict:
    tool = "area_by_class"
    q = {"area": area, "school_distance_m": school_distance_m, "include_geometry": include_geometry}
    if not isinstance(include_geometry, bool):
        return error(tool, "invalid_input", "include_geometry must be true or false.", "القيمة يجب أن تكون نعم أو لا.", query=q)
    try:
        a, cov, warnings, smask = _prepare(area, school_distance_m, q, "fhi")
    except A.AreaError as e:
        return fail(tool, e, q)
    cls = data.static_grids()["FHI_class"]

    study = A.layer_mask("any")

    def table(mask):
        m = mask & (cls > 0)
        n_valid = int(m.sum())
        n_all = int(mask.sum())
        outside = int((mask & ~study).sum())
        counts = np.bincount(cls[m].ravel(), minlength=6)
        rows = []
        for c in range(1, 6):
            n = int(counts[c])
            rows.append({"fhi_class": c, "class_en": FHI_CLASS_TEXT[c][0], "class_ar": FHI_CLASS_TEXT[c][1],
                         "cells": n, "area_km2": round(n * CELL_KM2, 2), "area_dunum": round(n * CELL_DUNUM),
                         "pct_of_valid_area": round(100.0 * n / n_valid, 2) if n_valid else None})
        return {"area_cells": n_all, "valid_cells": n_valid, "nodata_cells": n_all - n_valid,
                "nodata_cells_outside_study_area": outside, "nodata_cells_in_study_area": n_all - n_valid - outside,
                "pct_of_area_with_data": round(100.0 * n_valid / n_all, 2) if n_all else None,
                "valid_area_km2": round(n_valid * CELL_KM2, 2), "nodata_area_km2": round((n_all - n_valid) * CELL_KM2, 2),
                "classes": rows}

    whole = table(a.mask)
    if whole["valid_cells"] == 0:                       # require_coverage already refuses this (F04 guard)
        return error(tool, "no_data", "No cell of this area has flood susceptibility (FHI) data.",
                     "لا توجد خلايا ببيانات قابلية الفيضان في هذه المنطقة.", query=q)
    simple_area, tech_area = area_summary(a, cov)
    top = max(whole["classes"], key=lambda r: r["cells"])
    high = [r for r in whole["classes"] if r["fhi_class"] >= 4]
    pct_high = round(sum(r["pct_of_valid_area"] or 0 for r in high), 2)
    gap_en = (f" FHI data cover {whole['pct_of_area_with_data']:g} % of the area; the other {whole['nodata_area_km2']:g} km² "
              "have no data and are in no class.") if whole["nodata_cells"] else ""
    gap_ar = (f" تغطي بيانات القابلية {whole['pct_of_area_with_data']:g}٪ من المنطقة؛ أما الـ {whole['nodata_area_km2']:g} كم² "
              "الباقية فلا بيانات لها ولا تدخل في أي فئة.") if whole["nodata_cells"] else ""
    simple = {**simple_area, "valid_area_km2": whole["valid_area_km2"], "nodata_area_km2": whole["nodata_area_km2"],
              "pct_of_area_with_data": whole["pct_of_area_with_data"], "classes": [{k: r[k] for k in ("fhi_class", "class_en", "class_ar", "area_km2",
                                                              "area_dunum", "pct_of_valid_area")} for r in whole["classes"]],
              "message_en": (f"In {a.label_en}, the largest share of the area with FHI data is '{top['class_en']}' "
                             f"susceptibility ({top['pct_of_valid_area']:g} %); {pct_high:g} % of the area with FHI data is in "
                             "the High or Very high classes. These classes describe the place in general, not a flood on a "
                             "given day." + gap_en),
              "message_ar": (f"في {a.label_ar}، أكبر نسبة من المساحة ذات بيانات القابلية هي فئة '{top['class_ar']}' "
                             f"({top['pct_of_valid_area']:g}٪)؛ و{pct_high:g}٪ من المساحة ذات البيانات في الفئتين المرتفعة "
                             "والمرتفعة جدًا. تصف هذه الفئات المكان بشكل عام ولا تعني فيضانًا في يوم محدد." + gap_ar)}
    technical = {**tech_area, "fhi_classes": whole,
                 "class_rule": f"FHI rounded to {config.FHI_DECIMALS} decimals; breaks {list(config.FHI_BREAKS)}; "
                               "a value on a break goes to the lower class (T2)"}
    lims = ["static_vs_forecast", "not_validated", "cell_100m"]
    if whole["nodata_cells"]:
        warnings.append("fhi_nodata_cells_in_area")
    if smask is not None:
        d = float(school_distance_m)
        within, beyond = table(a.mask & smask), table(a.mask & ~smask)
        simple["schools"] = {**_g1_block(smask, d, f"within {d:g} m of a school", f"ضمن {d:g} م من مدرسة"),
                             "within": [{k: r[k] for k in ("fhi_class", "class_en", "area_km2", "pct_of_valid_area")}
                                        for r in within["classes"]],
                             "beyond": [{k: r[k] for k in ("fhi_class", "class_en", "area_km2", "pct_of_valid_area")}
                                        for r in beyond["classes"]]}
        technical["schools"] = {"within": within, "beyond": beyond,
                                "school_layer": "MoE 2015 primary layer (323 schools, Nablus)"}
        lims += ["schools_2015_nablus", "school_point"]
    geometry = {"type": "FeatureCollection", "features": [f for f in [A.display_geometry(a, {"role": "area"})] if f]}
    if include_geometry:
        try:
            feats = layers.cell_polygons(cls.astype("int32"), a.mask)
        except layers.TooLarge as exc:
            return layers.too_large_error(tool, exc, q, "class map", "خريطة الفئات")
        for f in feats:
            c = f["properties"]["code"]
            f["properties"] = {"role": "fhi_class", "fhi_class": c, "class_en": FHI_CLASS_TEXT[c][0],
                               "class_ar": FHI_CLASS_TEXT[c][1]}
        geometry["features"] += feats
    return ok(tool, {**q, "area_normalized": a.descriptor}, simple, technical,
              units={"area_km2": "km² (100 m cells)", "area_geometry_km2": "km² (exact shape)",
                     "area_dunum": "dunum (1,000 m²)", "pct_of_valid_area": "% of the cells with FHI data (valid area)",
                     "pct_of_area_with_data": "% of all the area's cells", "valid_area_km2": "km² (cells with FHI)",
                     "nodata_area_km2": "km² (cells without FHI)", "school_distance_m": "m"},
              fields=["fhi", "fhi_class", "area_km2", "area_dunum", "pct_of_valid_area", "cell"],
              warnings=warnings, limitations=lims,
              sources=area_sources(a) + ([source("moe_schools")] if smask is not None else []),
              geometry=geometry)
