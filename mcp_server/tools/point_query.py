"""Tool `point_query`: what the data say at one place (a point, a school or a named place).

Returns two blocks that are never combined (T10):
- static flood susceptibility of the 100 m cell: FHI value and class (Shadeed 2019);
- modelled runoff for tomorrow's forecast or for a hypothetical scenario: rain R, initial
  abstraction Ia = 0.2 S, R - Ia, runoff Q (SCS-CN), the runoff around the cell within 250 m and
  500 m (I2, cell centres, A3/A4) and the runoff status of decision T13.

Everything is computed with the validated project functions (`src.schools.i1_values`,
`neighbourhood_stats`, `src.screening.runoff_status`); the same functions produced the school
screening table that was checked in QGIS (Step 5.1).

15 Dec corrections: technical values (R, S, Ia, R - Ia, Q, I2 means and maxima) keep full
precision; simple outputs show runoff with the F07 display ('< 0.001 mm' for a positive Q below
the display precision, never '0'). The runoff status is unchanged (T13: Q > 0). A location must
use exactly ONE form (lat/lon, x/y, place_id or name): several forms are refused (F10.13).
"""
from __future__ import annotations

import numpy as np

from src import config
from src.grid import cell_center, cell_of
from src.schools import i1_values, neighbourhood_stats
from src.screening import runoff_status
from mcp_server import areas as A
from mcp_server import data
from mcp_server import gazetteer as gz
from mcp_server.responses import error, mm_display, mm_value, ok, source

TOOL = "point_query"

FHI_CLASS_TEXT = {
    0: ("No data", "لا توجد بيانات"),
    1: ("Very low", "منخفضة جدًا"), 2: ("Low", "منخفضة"), 3: ("Medium", "متوسطة"),
    4: ("High", "مرتفعة"), 5: ("Very high", "مرتفعة جدًا"),
}
STATUS_TEXT = {
    "runoff_at_school": (
        "The model computes runoff in this 100 m cell: the rain ({R:g} mm) is more than the soil can hold "
        "at the start ({Ia:g} mm), so the model computes {Qd} of runoff here.",
        "يحسب النموذج جريانًا في هذه الخلية (100 م): المطر ({R:g} مم) أكثر مما تحجزه التربة في البداية "
        "({Ia:g} مم)، فيحسب النموذج هنا جريانًا قدره {Qd_ar}."),
    "runoff_nearby": (
        "No runoff is computed in this cell, but runoff is computed in {p500:g} % of the cells within 500 m.",
        "لا يُحسب جريان في هذه الخلية، لكن يُحسب جريان في {p500:g}٪ من الخلايا ضمن 500 م."),
    "no_modelled_runoff": (
        "No runoff is computed in this cell or within 500 m. This does NOT guarantee safety: water from "
        "upslope, wadis or streets and blocked drains are not modelled.",
        "لا يُحسب جريان في هذه الخلية ولا ضمن 500 م. هذا لا يضمن السلامة: الماء القادم من المرتفعات أو "
        "الأودية أو الشوارع وانسداد المصارف غير ممثلة في النموذج."),
    "insufficient_data": (
        "There are not enough data at this place to describe the runoff.",
        "لا توجد بيانات كافية في هذا المكان لوصف الجريان."),
}
STATUS_SHORT = {
    "runoff_at_school": ("Runoff computed here", "جريان محسوب هنا"),
    "runoff_nearby": ("Runoff computed nearby (within 500 m)", "جريان محسوب بالقرب (ضمن 500 م)"),
    "no_modelled_runoff": ("No runoff computed within 500 m (not a guarantee of safety)",
                           "لا جريان محسوب ضمن 500 م (ليس ضمانًا للسلامة)"),
    "insufficient_data": ("Not enough data", "بيانات غير كافية"),
}
LOCATION_KEYS = ("lat", "lon", "x", "y", "place_id", "name")
LOCATION_FORMS = {"lat/lon": ("lat", "lon"), "x/y": ("x", "y"), "place_id": ("place_id",), "name": ("name",)}


def _r(v, nd=2):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else round(float(v), nd)


def _f(v):
    """Full-precision float for technical outputs (F07); None for NoData."""
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else float(v)


def location_forms(loc: dict) -> list:
    """Which location forms a location object uses (F10.13): one is required, several are refused."""
    return [f for f, keys in LOCATION_FORMS.items() if any(k in loc for k in keys)]


def resolve_location(loc) -> dict:
    """{x, y, label_en, label_ar, place (record) | None, kind}. Raises AreaError."""
    from mcp_server.tools.search_places import place_record
    if not isinstance(loc, dict) or not any(k in loc for k in LOCATION_KEYS):
        raise A.AreaError("invalid_input", "location needs lat/lon, x/y (EPSG:28191), place_id or name.",
                          "حدّد الموقع بخط العرض والطول أو باسم المكان.")
    forms = location_forms(loc)
    if len(forms) > 1:
        raise A.AreaError("invalid_input", f"location uses several forms at once ({', '.join(forms)}); "
                          "give exactly one: lat/lon, x/y (EPSG:28191), place_id or name.",
                          "الموقع محدد بأكثر من طريقة في الوقت نفسه؛ استخدم طريقة واحدة فقط.",
                          details={"forms": forms})
    if "name" in loc or "place_id" in loc:
        if "name" in loc:
            from mcp_server.tools.search_places import search_places
            r = search_places(loc["name"], limit=10)
            if not r["ok"]:
                e = r["error"]
                raise A.AreaError(e["code"], e["message_en"], e["message_ar"], details=e.get("details"))
            s = r["simple"]
            if s["resolution"] != "resolved":
                raise A.AreaError("ambiguous_place", s["message_en"], s["message_ar"], candidates=s["results"],
                                  details={"resolution": s["resolution"]})
            pid = s["results"][0]["place_id"]
        else:
            pid = str(loc["place_id"])
        try:
            ix = gz.load_index()
        except gz.GazetteerMissing as exc:
            raise A.AreaError("data_unavailable", str(exc), "قاعدة أسماء الأماكن غير متوفرة.") from None
        p = gz.get_place(ix, pid)
        if p is None:
            raise A.AreaError("unknown_place", f"Unknown place_id {pid!r}.", "معرّف المكان غير معروف.")
        rec = place_record(p)
        name_en = rec["simple"]["name_en"] or rec["simple"]["name_ar"]
        name_ar = rec["simple"]["name_ar"] or rec["simple"]["name_en"]
        if p["geometry_type"] == "polygon":
            raise A.AreaError("invalid_input", f"{name_en} is an area (governorate), not a point. Use an area tool "
                              "(runoff_scenario or area_by_class) for areas.",
                              f"{name_ar} منطقة (محافظة) وليست نقطة. استخدم أدوات المناطق.")
        if p["geometry_type"] == "unlocated":
            raise A.AreaError("data_unavailable", f"'{name_en}' has no verified location in our data.",
                              f"'{name_ar}' ليس له موقع موثّق في بياناتنا.", details={"place_id": pid})
        return {"x": float(p["x"]), "y": float(p["y"]), "label_en": name_en, "label_ar": name_ar,
                "place": rec, "kind": p["kind"], "normalized": {"place_id": pid}}
    if "lat" in loc or "lon" in loc:
        lat, lon = A._number(loc.get("lat"), "lat"), A._number(loc.get("lon"), "lon")
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise A.AreaError("invalid_input", "lat must be within -90..90 and lon within -180..180.",
                              "خط العرض أو الطول خارج المدى.")
        x, y = A._to_28191(lon, lat)
        norm = {"lat": lat, "lon": lon}
    else:
        x, y = A._number(loc.get("x"), "x"), A._number(loc.get("y"), "y")
        lon, lat = A.to_wgs84(x, y)
        norm = {"x": x, "y": y, "crs": config.CRS}
    return {"x": float(x), "y": float(y), "label_en": f"point {lat:.5f}, {lon:.5f}",
            "label_ar": f"النقطة {lat:.5f}، {lon:.5f}", "place": None, "kind": "point", "normalized": norm}


def cell_report(rows, cols, ctx: data.RainContext) -> list[dict]:
    """I1 + I2 + runoff status for cells (rows, cols) with the rain context; one dict per cell."""
    g = data.static_grids()
    rows, cols = np.atleast_1d(rows), np.atleast_1d(cols)
    i1 = i1_values(rows, cols, ctx.R, g["S"], ctx.Q, g["FHI"])
    n250 = neighbourhood_stats(ctx.Q, rows, cols, 250)
    n500 = neighbourhood_stats(ctx.Q, rows, cols, 500)
    out = []
    for k in range(len(rows)):
        a, b, c = i1.iloc[k], n250.iloc[k], n500.iloc[k]
        R, S, Ia, Q = (_f(a["R_mm"]), _f(a["S_mm"]), _f(a["Ia_mm"]), _f(a["Q_mm"]))
        status = runoff_status(Q,
                               float(c["pct_runoff_500"]), c["coverage_500"])
        cls = int(a["fhi_class"])
        out.append({
            "row": int(rows[k]), "col": int(cols[k]), "data_status": a["data_status"],
            "fhi": _r(a["fhi"]), "fhi_class": cls, "fhi_class_en": FHI_CLASS_TEXT[cls][0],
            "fhi_class_ar": FHI_CLASS_TEXT[cls][1],
            "S_mm": S, "Ia_mm": Ia, "R_mm": R, "R_minus_Ia_mm": None if R is None or Ia is None else R - Ia,
            "Q_mm": Q, "runoff_status": status,
            "i2_250": {"Q_mean_mm": _f(b["Q_mean_250"]), "Q_max_mm": _f(b["Q_max_250"]),
                       "pct_cells_with_runoff": _r(b["pct_runoff_250"], 1), "valid_cells": int(b["n_valid_250"]),
                       "window_cells": 21, "coverage_pct": _r(b["pct_valid_250"], 1), "coverage_status": b["coverage_250"]},
            "i2_500": {"Q_mean_mm": _f(c["Q_mean_500"]), "Q_max_mm": _f(c["Q_max_500"]),
                       "pct_cells_with_runoff": _r(c["pct_runoff_500"], 1), "valid_cells": int(c["n_valid_500"]),
                       "window_cells": 81, "coverage_pct": _r(c["pct_valid_500"], 1), "coverage_status": c["coverage_500"]},
        })
    return out


def governorate_of_cell(row: int, col: int) -> dict:
    """Governorate whose polygon contains the cell centre ({} values None if none)."""
    lab, info = A.governorate_labels()
    i = int(lab[row, col])
    if i == 0:
        return {"pcode": None, "name_en": None, "name_ar": None}
    pcode, en = info[i - 1]
    try:
        ar = gz.load_index().places.loc[f"gov:{pcode}", "name_ar"]
    except (gz.GazetteerMissing, KeyError):
        ar = None
    return {"pcode": pcode, "name_en": en, "name_ar": ar}


def status_sentence(rep: dict) -> tuple[str, str]:
    en, ar = STATUS_TEXT[rep["runoff_status"]]
    vals = {"R": _r(rep["R_mm"], 3) or 0, "Ia": _r(rep["Ia_mm"], 3) or 0,
            "Qd": mm_display(rep["Q_mm"]), "Qd_ar": mm_display(rep["Q_mm"], "ar"),
            "p500": rep["i2_500"]["pct_cells_with_runoff"] or 0}
    return en.format(**vals), ar.format(**vals)


def rain_error(tool, err, query):
    code, en, ar, details = err
    return error(tool, code, en, ar, query=query, details=details)


def _static_result(loc: dict, row: int, col: int, q: dict) -> dict:
    """The part of the answer that needs no rain (17 Dec): the susceptibility of the cell, without any rain or runoff value."""
    g = data.static_grids()
    fhi, cls = _r(g["FHI"][row, col]), int(g["FHI_class"][row, col])
    gov = governorate_of_cell(row, col)
    lon, lat = A.to_wgs84(loc["x"], loc["y"])
    return ok(TOOL, {**q, "rain_mode": "none", "forecast_date": None, "run_id": None, "location_normalized": loc["normalized"]},
              {"place_en": loc["label_en"], "place_ar": loc["label_ar"], "governorate_en": gov["name_en"], "governorate_ar": gov["name_ar"],
               "static_susceptibility": {"fhi_class": cls, "class_en": FHI_CLASS_TEXT[cls][0], "class_ar": FHI_CLASS_TEXT[cls][1], "fhi": fhi}},
              {"row": row, "col": col, "fhi": fhi, "fhi_class": cls},
              units={"fhi": "index (no unit)", "fhi_class": "class 1-5"}, fields=["fhi", "fhi_class"],
              warnings=[] if cls else ["partial_nodata"],
              limitations=["static_vs_forecast", "cell_100m"] + ([("school_point" if loc["kind"] == "school" else "named_points")] if loc["place"] else []),
              sources=[source("fhi")] + ([source(loc["place"]["technical"]["source"])] if loc["place"] else []),
              geometry={"type": "FeatureCollection", "features": [
                  {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                   "properties": {"role": "query_point", "label_en": loc["label_en"], "label_ar": loc["label_ar"]}}]})


def point_query(location: dict, rain_mode: str = "forecast", scenario_mm=None, forecast_date=None,
                run_id=None, now=None) -> dict:
    q = {"location": location, "rain_mode": rain_mode, "scenario_mm": scenario_mm,
         "forecast_date": forecast_date, "run_id": run_id}
    try:
        loc = resolve_location(location)
    except A.AreaError as e:
        return error(TOOL, e.code, e.en, e.ar, query=q, candidates=e.candidates, details=e.details)
    row, col = cell_of(loc["x"], loc["y"])
    row, col = int(row), int(col)
    if row < 0:
        return error(TOOL, "outside_coverage", f"{loc['label_en']} lies outside the data grid (West Bank only).",
                     f"{loc['label_ar']} خارج شبكة البيانات (الضفة الغربية فقط).", query=q)
    g = data.static_grids()
    if not (np.isfinite(g["S"][row, col]) or np.isfinite(g["FHI"][row, col])):
        return error(TOOL, "no_data", f"The 100 m cell at {loc['label_en']} has no data (NoData is never shown as 0). "
                     "It may lie outside the West Bank data area.",
                     f"خلية 100 م عند {loc['label_ar']} بلا بيانات (لا تُعرض كصفر).", query=q,
                     details={"row": row, "col": col})
    ctx, err = data.rain_context(rain_mode, scenario_mm, forecast_date, run_id, now=now)
    if err:
        r = rain_error(TOOL, err, q)
        if err[0] == "no_forecast":                        # still an error: only the rain part is missing
            r["error"].setdefault("details", {})["static_result"] = _static_result(loc, row, col, q)
        return r
    rep = cell_report(row, col, ctx)[0]
    cx, cy = (float(v) for v in cell_center(row, col))
    st_en, st_ar = status_sentence(rep)
    warnings = list(ctx.warnings)
    if rep["data_status"] != "ok":
        warnings.append("partial_nodata")
    if rep["i2_500"]["coverage_status"] != "ok":
        warnings.append("neighbourhood_partial_coverage")
    gov = governorate_of_cell(row, col)
    simple = {
        "place_en": loc["label_en"], "place_ar": loc["label_ar"],
        "governorate_en": gov["name_en"], "governorate_ar": gov["name_ar"],
        "rain_source": ctx.simple,
        "static_susceptibility": {
            "fhi_class": rep["fhi_class"], "class_en": rep["fhi_class_en"], "class_ar": rep["fhi_class_ar"],
            "fhi": rep["fhi"],
            "meaning_en": "How susceptible this place is to flooding in general (relative class, 1 = very low, "
                          "5 = very high). It does not say that a flood will happen on a given day.",
            "meaning_ar": "مدى قابلية هذا المكان للفيضان بشكل عام (فئة نسبية من 1 منخفضة جدًا إلى 5 مرتفعة جدًا). "
                          "لا تعني أن فيضانًا سيحدث في يوم محدد."},
        "modelled_runoff": {
            "status": rep["runoff_status"], "status_en": STATUS_SHORT[rep["runoff_status"]][0],
            "status_ar": STATUS_SHORT[rep["runoff_status"]][1], "explanation_en": st_en, "explanation_ar": st_ar,
            "rain_mm": _r(rep["R_mm"], 3), "soil_holds_first_mm": _r(rep["Ia_mm"], 3),
            "runoff_mm": mm_value(rep["Q_mm"]), "runoff_display": mm_display(rep["Q_mm"]),
            "runoff_display_ar": mm_display(rep["Q_mm"], "ar"),
            "pct_cells_with_runoff_within_250m": rep["i2_250"]["pct_cells_with_runoff"],
            "pct_cells_with_runoff_within_500m": rep["i2_500"]["pct_cells_with_runoff"]},
        "shown_separately_en": "Susceptibility and modelled runoff are shown side by side and never combined into one score.",
        "shown_separately_ar": "تُعرض القابلية والجريان المحسوب جنبًا إلى جنب ولا تُدمج في رقم واحد.",
    }
    technical = {**rep, "cell_centre_x": cx, "cell_centre_y": cy, "query_x": loc["x"], "query_y": loc["y"],
                 "rain": ctx.technical, "place": loc["place"]["technical"] if loc["place"] else None,
                 "i2_rule": "cells whose centre is within 250 m (21 cells) / 500 m (81 cells) of this cell's centre "
                            "(A3); statistics only when >= 50 % of the cells are valid (A4)",
                 "runoff_status_rule": "T13: NoData -> insufficient_data; Q > 0 here -> runoff_at_school; 500 m "
                                       "coverage insufficient -> insufficient_data; any Q > 0 within 500 m -> "
                                       "runoff_nearby; else no_modelled_runoff"}
    lims = ["static_vs_forecast", "no_routing", "no_drainage", "dry_soil_S", "not_validated", "cell_100m"]
    lims += ctx.limitations
    if loc["place"]:
        lims.append("school_point" if loc["kind"] == "school" else "named_points")
    lon, lat = A.to_wgs84(loc["x"], loc["y"])
    clon, clat = A.to_wgs84(cx, cy)
    h = config.CELL_SIZE / 2
    corners = [A.to_wgs84(cx + dx, cy + dy) for dx, dy in ((-h, -h), (h, -h), (h, h), (-h, h), (-h, -h))]
    geometry = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
         "properties": {"role": "query_point", "label_en": loc["label_en"], "label_ar": loc["label_ar"]}},
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[list(c) for c in corners]]},
         "properties": {"role": "cell_100m", "row": row, "col": col, "fhi_class": rep["fhi_class"],
                        "Q_mm": rep["Q_mm"], "runoff_status": rep["runoff_status"]}},
    ]}
    srcs = [source("fhi"), source("S")] + ctx.sources
    if loc["place"]:
        srcs.append(source(loc["place"]["technical"]["source"]))
    return ok(TOOL, {**q, "location_normalized": loc["normalized"]}, simple, technical,
              units={"fhi": "index (no unit)", "fhi_class": "class 1-5", "S_mm": "mm", "Ia_mm": "mm",
                     "R_mm": "mm per local day", "R_minus_Ia_mm": "mm", "Q_mm": "mm", "Q_mean_mm": "mm",
                     "Q_max_mm": "mm", "pct_cells_with_runoff": "% of valid cells", "coverage_pct": "% of window cells",
                     "cell_centre_x": "m (EPSG:28191)", "cell_centre_y": "m (EPSG:28191)"},
              fields=["fhi", "fhi_class", "S_mm", "Ia_mm", "R_mm", "R_minus_Ia_mm", "Q_mm", "runoff_status",
                      "neighbourhood", "coverage", "cell"],
              warnings=warnings, limitations=lims, sources=srcs, geometry=geometry)
