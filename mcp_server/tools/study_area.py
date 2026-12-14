"""Tool `resolve_study_area`: turn a governorate, place + distance, point + distance, drawn polygon
or the whole study area into one checked area: size, data coverage, governorates touched, outline.

The returned `area` descriptor (in `query.area_normalized`) can be passed unchanged to the other
area tools `runoff_scenario` and `area_by_class`. `schools_near` does not take an area descriptor:
it takes a school, place, name or point and a distance (finding F10.8, 15 Dec).

Coverage is layer-specific (F04): here the headline `data_coverage_pct` is the share of the area's
cells where S or FHI has data, and `fhi_coverage_pct` / `soil_coverage_pct` give each layer.
"""
from __future__ import annotations

from mcp_server import areas as A
from mcp_server.responses import error, ok, source

TOOL = "resolve_study_area"


def fail(tool, e: A.AreaError, query):
    return error(tool, e.code, e.en, e.ar, query=query, candidates=e.candidates, details=e.details)


def area_summary(area: A.Area, cov: dict) -> tuple[dict, dict]:
    """Simple and technical blocks that describe an area (shared by all area tools)."""
    simple = {
        "area_label_en": area.label_en, "area_label_ar": area.label_ar,
        "area_km2": round(cov["area_cells_km2"], 2), "area_dunum": round(cov["area_cells_dunum"]),
        "area_geometry_km2": round(cov["area_geometry_km2"], 2) if cov["area_geometry_km2"] is not None else None,
        "data_coverage_pct": cov["valid_share_pct"], "coverage_status": cov["coverage_status"],
        "coverage_layer": cov["coverage_layer"],
        "fhi_coverage_pct": cov["layers"]["FHI"]["valid_share_pct"],
        "soil_coverage_pct": cov["layers"]["S"]["valid_share_pct"],
        "governorates": [{"name_en": g["name_en"], "name_ar": g["name_ar"], "share_pct": g["share_pct"]}
                         for g in cov["governorates"]],
    }
    technical = {
        "area_kind": area.kind, "cells": cov["cells"], "valid_cells": cov["valid_cells"],
        "coverage_layer": cov["coverage_layer"], "study_area_cells": cov["study_area_cells"],
        "cells_outside_study_area": cov["cells_outside_study_area"], "coverage_by_layer": cov["layers"],
        "area_cells_m2": cov["area_cells_m2"], "area_geometry_km2": cov["area_geometry_km2"],
        "area_geometry_outside_grid_km2": cov["area_geometry_outside_grid_km2"],
        "area_rule": "area_km2 counts whole 100 m cells whose centre is inside (cell-centre rule); "
                     "area_geometry_km2 is the exact area of the shape; they differ, most for small areas",
        "cells_outside_governorates": cov["cells_outside_governorates"],
        "latrun_no_mans_land": cov["latrun_no_mans_land"], "governorates": cov["governorates"],
        "centre_x": area.centre_xy[0] if area.centre_xy else None,
        "centre_y": area.centre_xy[1] if area.centre_xy else None,
        "radius_m": area.radius_m, "cell_rule": "a 100 m cell belongs to the area when its centre lies inside",
        "notes": area.notes,
        "place": area.place["technical"] if area.place else None,
    }
    return simple, technical


def area_sources(area: A.Area) -> list:
    keys = ["codab", "S", "fhi"]
    if area.place:
        src = area.place["technical"]["source"]
        linked = str(area.place["technical"].get("linked_to") or "")
        keys += [src] + (["geonames"] if linked.startswith("gn:") else []) + (["pcbs_localities"] if linked.startswith("pcbs:") else [])
    return [source(k) for k in dict.fromkeys(keys)]


def resolve_study_area(area: dict) -> dict:
    q = {"area": area}
    try:
        a = A.resolve(area)
        cov = A.coverage(a)
        warnings = A.require_coverage(a, cov)
    except A.AreaError as e:
        return fail(TOOL, e, q)
    simple, technical = area_summary(a, cov)
    if cov["latrun_no_mans_land"]:
        warnings.append("includes_latrun_no_mans_land")
    if cov["cells_outside_governorates"]:
        warnings.append("cells_outside_governorates")
    simple["message_en"] = (f"{a.label_en}: {simple['area_km2']:g} km² ({simple['area_dunum']:,} dunums); "
                            f"flood data cover {simple['data_coverage_pct']:g} % of it "
                            f"(susceptibility FHI {simple['fhi_coverage_pct']:g} %, soil storage S for runoff "
                            f"{simple['soil_coverage_pct']:g} %).")
    simple["message_ar"] = (f"{a.label_ar}: {simple['area_km2']:g} كم² ({simple['area_dunum']:,} دونم)؛ "
                            f"تغطي بيانات الفيضان {simple['data_coverage_pct']:g}٪ منها "
                            f"(قابلية الفيضان {simple['fhi_coverage_pct']:g}٪، وقدرة التربة على الحجز اللازمة "
                            f"للجريان {simple['soil_coverage_pct']:g}٪).")
    lims = ["cell_100m"] + (["named_points"] if a.place and a.kind == "circle" else [])
    if a.place and a.place["simple"]["kind"] == "school":
        lims.append("school_point")
    return ok(TOOL, {**q, "area_normalized": a.descriptor}, simple, technical,
              units={"area_km2": "km²", "area_dunum": "dunum (1,000 m²)", "area_cells_m2": "m²",
                     "area_geometry_km2": "km² (exact shape)", "data_coverage_pct": "% of the area's cells with S or FHI",
                     "fhi_coverage_pct": "% of the area's cells with FHI", "soil_coverage_pct": "% of the area's cells with S",
                     "share_pct": "% of the area's cells", "radius_m": "m",
                     "centre_x": "m (EPSG:28191)", "centre_y": "m (EPSG:28191)"},
              fields=["area_km2", "area_dunum", "coverage", "cell", "governorate"],
              warnings=warnings, limitations=lims, sources=area_sources(a),
              geometry=A.display_geometry(a))
