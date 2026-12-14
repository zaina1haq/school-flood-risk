"""Mock assistant for building and testing the interface (Step 9.2) before the real one (9.1) is connected.

It follows app/contract.py exactly and answers a few kinds of Arabic questions with the project's REAL data,
using simple keyword rules instead of a language model:
- a point on the map          -> FHI class, S, Ia at the cell + schools within the radius (default 500 m)
- a polygon on the map        -> schools inside with FHI class and runoff status + FHI class areas
- a locality name in the text -> the PCBS locality polygon as the study area (same as a polygon)
- a school id or "مدرسة" + a selected school -> school profile
- "سكان" / "عدد المدارس"       -> PCBS indicator (src/pcbs.py)
- "ما هو / ماذا يعني / لماذا / كيف" -> document passages with page (src/rag.py)
- "غيّر إلى 800 م" after a point -> same point, new radius (context)
Anything else gets one clarifying question. It is clearly labelled as a mock in every response.
"""
from __future__ import annotations

import re
import time
from functools import lru_cache

import numpy as np
import pandas as pd

from src import config  # noqa: F401  (first: PROJ paths)

import geopandas as gpd  # noqa: E402
from shapely.geometry import Point, mapping, shape  # noqa: E402

from app.contract import empty_response  # noqa: E402
from src.fhi import fhi_label  # noqa: E402
from src.grid import read_raster  # noqa: E402

MOCK_NOTE = "⚙️ وضع تجريبي: هذه الإجابة من مساعد تجريبي (mock) لاختبار الواجهة، وليست من المساعد النهائي."
DEFAULT_RADIUS_M = 500
FHI_AR = {0: "لا توجد بيانات", 1: "منخفض جداً", 2: "منخفض", 3: "متوسط", 4: "مرتفع", 5: "مرتفع جداً"}
STATUS_AR = {"runoff_at_school": "جريان عند المدرسة", "runoff_nearby": "جريان قريب (ضمن 500 م)",
             "no_modelled_runoff": "لا جريان في النموذج", "insufficient_data": "بيانات غير كافية"}
NOT_GUARANTEE = "عدم وجود جريان في النموذج ليس ضماناً للسلامة: لا يوجد توجيه للمياه، والمطر يومي بدون شدة، والتوقع تشغيل واحد بدقة 9 كم."
SOURCES = {
    "schools": {"title": "MoE/UNICEF West Bank schools 2015 (HDX)", "url": "https://data.humdata.org/dataset/0306a338-951c-45ec-a9b1-184a0f099d05", "date": "2015"},
    "fhi": {"title": "Flood Hazard Index, Shadeed (2019)", "url": "https://journals.najah.edu//media/journals/full_texts/1_ErPaXt6.pdf", "date": "2019"},
    "s": {"title": "Retention S (SCS-CN), Shadeed & Almasri (2010)", "url": "", "date": "2010"},
    "forecast": {"title": "Open-Meteo, ECMWF IFS HRES 9 km (CC BY 4.0)", "url": "https://open-meteo.com", "date": ""},
    "localities": {"title": "PCBS, Localities Palestine (Spatial Data Download Hub)", "url": "https://geospatial-file-download-center-pcbs.hub.arcgis.com", "date": "2023-09-05"},
}


# ------------------------------------------------------------------ data (read once)

@lru_cache(maxsize=1)
def _rasters():
    F, prof = read_raster(config.FHI_PATH)
    S, _ = read_raster(config.S_PATH)
    return F, S, prof["transform"]


@lru_cache(maxsize=1)
def _schools() -> gpd.GeoDataFrame:
    return gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer="schools").to_crs(config.CRS)


@lru_cache(maxsize=1)
def _screening() -> tuple[pd.DataFrame, str, str]:
    """Latest forecast screening table (by forecast day) and its run name and day."""
    runs = sorted(config.RESULTS.glob("school_screening_nablus_ecmwf_ifs_*.csv"))
    if not runs:
        return pd.DataFrame(), "", ""
    tabs = [(pd.read_csv(p, encoding="utf-8-sig", dtype={"window_local_date": str}), p) for p in runs]
    t, p = max(tabs, key=lambda tp: (str(tp[0]["window_local_date"].iloc[0]), tp[1].name))
    return t, str(t["run"].iloc[0]), str(t["window_local_date"].iloc[0])


@lru_cache(maxsize=1)
def _localities() -> gpd.GeoDataFrame | None:
    p = config.PCBS_LOCALITIES_PATH
    return gpd.read_file(p, layer="localities") if p.exists() else None


def _cell(x: float, y: float):
    r = int(np.floor((config.GRID_TOP - y) / config.CELL_SIZE))
    c = int(np.floor((x - config.GRID_LEFT) / config.CELL_SIZE))
    return (r, c) if 0 <= r < config.GRID_HEIGHT and 0 <= c < config.GRID_WIDTH else None


def _to_28191(geom_4326):
    return gpd.GeoSeries([geom_4326], crs=4326).to_crs(config.CRS).iloc[0]


def _fc(gdf: gpd.GeoDataFrame, props: list[str]) -> dict:
    g = gdf.to_crs(4326)
    feats = [{"type": "Feature", "geometry": mapping(geom),
              "properties": {k: (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v))
                             for k, v in row.items() if k in props}}
             for geom, (_, row) in zip(g.geometry, g.iterrows())]
    return {"type": "FeatureCollection", "features": feats}


def _trace(tool, args, summary, t0, status="ok"):
    return {"tool": tool, "arguments": args, "result_summary": summary, "status": status,
            "duration_ms": int((time.time() - t0) * 1000)}


# ------------------------------------------------------------------ text parsing

def _radius(text: str) -> int | None:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(كم|كيلو|km)", text)
    if m:
        return int(float(m.group(1).replace(",", ".")) * 1000)
    m = re.search(r"(\d+)\s*(م\b|متر|m\b)", text)
    return int(m.group(1)) if m else None


def _norm(t: str) -> str:
    t = re.sub(r"[ً-ْـ]", "", str(t))
    return re.sub("[إأآ]", "ا", t).replace("ة", "ه").replace("ى", "ي").strip()


def _locality_in_text(text: str):
    loc = _localities()
    if loc is None:
        return None
    nab = loc[loc["gov_code"] == "1115"]
    t = _norm(text)
    hits = [r for r in nab.itertuples() if _norm(r.name_ar) and re.search(rf"(^|\s|ب|في|ل){re.escape(_norm(r.name_ar))}($|\s|[؟?.,،])", t)]
    hits += [r for r in nab.itertuples() if r.name_en and r.name_en.lower() in text.lower() and r not in hits]
    return max(hits, key=lambda r: len(r.name_ar)) if hits else None


# ------------------------------------------------------------------ answers

def _point_answer(lon, lat, radius, t0):
    r = empty_response()
    pt = _to_28191(Point(lon, lat))
    cell = _cell(pt.x, pt.y)
    r["trace"].append(_trace("resolve_study_area", {"point": [lon, lat], "radius_m": radius},
                             "outside coverage" if cell is None else f"cell row {cell[0]}, col {cell[1]}", t0))
    if cell is None:
        r.update(status="ok", text="📍 هذه النقطة **خارج نطاق التغطية** (الضفة الغربية، شبكة 100 م). لا توجد بيانات FHI أو S هنا.",
                 limitations=["البيانات تغطي الضفة الغربية فقط."])
        return r
    F, S, _ = _rasters()
    fhi, s = F[cell], S[cell]
    from src.fhi import classify_fhi
    cls = int(classify_fhi(np.array([fhi]))[0]) if np.isfinite(fhi) else 0
    sch = _schools()
    d = sch.distance(pt)
    near = sch[d <= radius].assign(dist_m=d[d <= radius].round(1)).sort_values("dist_m")
    scr, run, day = _screening()
    if len(scr):
        near = near.merge(scr[["school_id", "runoff_status", "fhi_class_label", "Q_mm"]], on="school_id", how="left")
    r["trace"].append(_trace("point_query", {"x": round(pt.x, 1), "y": round(pt.y, 1)},
                             f"FHI {fhi:.2f} class {cls}, S {s:.0f} mm" if np.isfinite(fhi) else "NoData", t0))
    r["trace"].append(_trace("schools_near", {"radius_m": radius, "source": "moe2015"}, f"{len(near)} schools", t0))
    s_txt = f"{s:.0f} ملم (Ia = {0.2 * s:.0f} ملم)" if np.isfinite(s) else "لا توجد بيانات"
    lines = [f"📍 **النقطة المختارة**: مؤشر خطر الفيضان FHI = **{fhi:.2f}** ← الفئة **{FHI_AR[cls]}**." if np.isfinite(fhi)
             else "📍 **النقطة المختارة**: لا توجد قيمة FHI لهذه الخلية (NoData، لا تُملأ).",
             f"سعة الاحتفاظ S = {s_txt}.",
             f"🏫 عدد المدارس ضمن **{radius} م** (مسافة مستقيمة): **{len(near)}**."]
    if len(near):
        lines.append("أقربها: " + "، ".join(f"{n} ({dd:.0f} م)" for n, dd in zip(near["name_ar"].head(3), near["dist_m"].head(3))))
    r["text"] = "\n\n".join(lines)
    r["layers"] = [
        {"id": "point", "title_ar": "النقطة المختارة", "kind": "points",
         "geojson": {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": mapping(Point(lon, lat)),
                                                                "properties": {"FHI": round(float(fhi), 2) if np.isfinite(fhi) else None}}]},
         "style": {"color": "#1f2937", "radius": 7}, "popup_fields": ["FHI"]},
        {"id": "buffer", "title_ar": f"دائرة {radius} م", "kind": "study_area",
         "geojson": _fc(gpd.GeoDataFrame({"radius_m": [radius]}, geometry=[pt.buffer(radius)], crs=config.CRS), ["radius_m"]),
         "style": {"color": "#2563eb", "fill_color": "#2563eb", "weight": 2}, "popup_fields": ["radius_m"]},
    ]
    if len(near):
        r["layers"].append({"id": "schools", "title_ar": "المدارس", "kind": "schools",
                            "geojson": _fc(gpd.GeoDataFrame(near, geometry="geometry", crs=config.CRS),
                                           ["school_id", "name_ar", "dist_m", "runoff_status", "fhi_class_label"]),
                            "style": {"color": "#7c3aed", "radius": 6}, "popup_fields": ["school_id", "name_ar", "dist_m", "runoff_status"]})
        r["table"] = {"title_ar": f"المدارس ضمن {radius} م", "columns": ["school_id", "الاسم", "المسافة (م)", "فئة FHI", "حالة الجريان"],
                      "rows": [[a, b, c, d if isinstance(d, str) else "", STATUS_AR.get(e, "")] for a, b, c, d, e in
                               zip(near["school_id"], near["name_ar"], near["dist_m"], near.get("fhi_class_label", [""] * len(near)),
                                   near.get("runoff_status", [""] * len(near)))],
                      "units": {"المسافة (م)": "m"}}
    r["sources"] = [SOURCES["fhi"], SOURCES["s"], SOURCES["schools"]]
    r["technical"] = {"crs": config.CRS, "distance_method": "straight line between points (EPSG:28191)",
                      "cell": {"row": cell[0], "col": cell[1]}, "run": run, "window_local_date": day}
    r["context"] = {"point": [lon, lat], "radius_m": radius}
    return r


def _area_answer(geom_4326, title_ar, t0, extra_source=None):
    r = empty_response()
    poly = _to_28191(geom_4326)
    from rasterio.features import geometry_mask
    F, S, transform = _rasters()
    from src.fhi import classify_fhi
    mask = geometry_mask([mapping(poly)], out_shape=F.shape, transform=transform, invert=True)  # cell centres
    cls = classify_fhi(F[mask])
    counts = pd.Series(cls).value_counts()
    sch = _schools()
    inside = sch[sch.within(poly)]
    scr, run, day = _screening()
    if len(scr):
        inside = inside.merge(scr[["school_id", "runoff_status", "fhi_class_label", "Q_mm"]], on="school_id", how="left")
    area_km2 = poly.area / 1e6
    r["trace"] += [_trace("resolve_study_area", {"polygon": title_ar}, f"{area_km2:.3f} km2", t0),
                   _trace("area_by_class", {"layer": "fhi_class"}, f"{int(mask.sum())} cells", t0),
                   _trace("schools_in_area", {"source": "moe2015"}, f"{len(inside)} schools", t0)]
    if mask.sum() == 0:
        r["text"] = f"المنطقة ({title_ar}) **خارج نطاق التغطية** أو أصغر من خلية 100 م."
        return r
    rows = [[FHI_AR[k], int(counts.get(k, 0)), round(counts.get(k, 0) * 0.01, 2), round(counts.get(k, 0) * 10.0, 0),
             round(100 * counts.get(k, 0) / mask.sum(), 1)] for k in (5, 4, 3, 2, 1, 0) if counts.get(k, 0)]
    st = inside["runoff_status"].value_counts().to_dict() if len(inside) and "runoff_status" in inside else {}
    lines = [f"🗺️ **{title_ar}**: المساحة {area_km2:.2f} كم² ({area_km2 * 1000:.0f} دونم).",
             f"🏫 عدد المدارس داخلها: **{len(inside)}**."]
    if st:
        lines.append(f"حالة الجريان حسب توقع {day}: " + "، ".join(f"{STATUS_AR.get(k, k)} {v}" for k, v in st.items()) + ".")
    hi = sum(r_[1] for r_ in rows if r_[0] in (FHI_AR[5], FHI_AR[4]))
    lines.append(f"نسبة المساحة في فئة FHI مرتفعة أو مرتفعة جداً: **{100 * hi / mask.sum():.0f}%** (حسب مراكز خلايا 100 م).")
    r["text"] = "\n\n".join(lines)
    r["layers"] = [{"id": "area", "title_ar": title_ar, "kind": "study_area",
                    "geojson": _fc(gpd.GeoDataFrame({"name": [title_ar], "area_km2": [round(area_km2, 3)]}, geometry=[poly], crs=config.CRS), ["name", "area_km2"]),
                    "style": {"color": "#2563eb", "fill_color": "#2563eb", "weight": 2}, "popup_fields": ["name", "area_km2"]}]
    if len(inside):
        r["layers"].append({"id": "schools", "title_ar": "المدارس", "kind": "schools",
                            "geojson": _fc(gpd.GeoDataFrame(inside, geometry="geometry", crs=config.CRS),
                                           ["school_id", "name_ar", "fhi_class_label", "runoff_status"]),
                            "style": {"color": "#7c3aed", "radius": 6}, "popup_fields": ["school_id", "name_ar", "fhi_class_label", "runoff_status"]})
    r["table"] = {"title_ar": "مساحة فئات مؤشر خطر الفيضان", "columns": ["الفئة", "خلايا", "كم²", "دونم", "%"], "rows": rows,
                  "units": {"كم²": "km2", "دونم": "dunum", "%": "percent of valid cells"}}
    r["sources"] = [SOURCES["fhi"], SOURCES["schools"], SOURCES["forecast"]] + ([extra_source] if extra_source else [])
    r["limitations"] = [NOT_GUARANTEE] if st.get("no_modelled_runoff") else []
    r["technical"] = {"crs": config.CRS, "area_method": "cells whose centre is inside the polygon; 1 cell = 0.01 km2 = 10 dunums",
                      "run": run, "window_local_date": day, "valid_cells": int(mask.sum())}
    r["context"] = {"polygon": mapping(geom_4326), "title_ar": title_ar}
    return r


def _school_answer(school_id, t0):
    r = empty_response()
    scr, run, day = _screening()
    row = scr[scr["school_id"] == school_id]
    r["trace"].append(_trace("school_profile", {"school_id": school_id}, "found" if len(row) else "not found", t0))
    if row.empty:
        r["text"] = f"لم أجد المدرسة {school_id}."
        return r
    s = row.iloc[0]
    r["text"] = "\n\n".join([
        f"🏫 **{s['name_ar']}** ({school_id})",
        f"الجزء الأول (ثابت): FHI = {s['fhi']:.2f} ← **{FHI_AR.get(int(s['fhi_class']), '')}**.",
        f"الجزء الثاني (توقع {day}): المطر R = {s['R_mm']:.1f} ملم، الفاقد الأولي Ia = {s['Ia_mm']:.0f} ملم، الجريان Q = {s['Q_mm']:.1f} ملم.",
        f"ضمن 500 م: متوسط Q = {s['Q_mean_500']:.2f} ملم، نسبة الخلايا التي فيها جريان {s['pct_runoff_500']:.0f}%.",
        f"حالة الجريان: **{STATUS_AR.get(s['runoff_status'], s['runoff_status'])}**."])
    sch = _schools()
    g = sch[sch["school_id"] == school_id]
    r["layers"] = [{"id": "school", "title_ar": s["name_ar"], "kind": "schools", "geojson": _fc(g, ["school_id", "name_ar"]),
                    "style": {"color": "#7c3aed", "radius": 8}, "popup_fields": ["school_id", "name_ar"]}]
    cols = ["fhi", "fhi_class_label", "R_mm", "S_mm", "Ia_mm", "Q_mm", "Q_mean_250", "Q_mean_500", "pct_runoff_500", "coverage_500", "runoff_status"]
    r["table"] = {"title_ar": "ملف المدرسة", "columns": ["المؤشر", "القيمة"], "rows": [[c, s[c] if not isinstance(s[c], float) else round(s[c], 2)] for c in cols],
                  "units": {}}
    r["sources"] = [SOURCES["schools"], SOURCES["fhi"], SOURCES["forecast"]]
    r["limitations"] = [NOT_GUARANTEE] if s["runoff_status"] == "no_modelled_runoff" else []
    r["technical"] = {"crs": config.CRS, "run": run, "window_local_date": day}
    r["context"] = {"school_id": school_id}
    return r


def _pcbs_answer(text, t0):
    from src import pcbs
    r = empty_response()
    loc = _locality_in_text(text)
    if "مدارس" in text or "مدرسة" in text:
        ind, geo = "schools_all_authorities", "نابلس"
    else:
        ind, geo = "population_estimate", (loc.loc_code if loc is not None else None)
    if geo is None:
        r.update(status="clarify", text="عن أي تجمع سكاني تسأل؟ اكتب اسمه (مثلاً: بيتا، حوارة، نابلس).",
                 options=["سكان بيتا", "سكان حوارة", "سكان نابلس"])
        return r
    res = pcbs.indicator(ind, geo)
    r["trace"].append(_trace("pcbs_indicator", {"indicator": ind, "geography": geo, "period": None}, res["status"], t0))
    if res["status"] != "ok":
        r["text"] = f"لا توجد قيمة منشورة ({res['status']})."
        return r
    r["text"] = (f"📊 {res['label_ar']} — **{res['geography_name_ar']}** ({res['period']}): **{res['value']:,.0f}** "
                 f"({res['data_type']}).\n\nالمصدر: {res['source_title']}.")
    r["table"] = {"title_ar": "PCBS", "columns": ["المؤشر", "المنطقة", "الفترة", "القيمة", "الوحدة", "نوع البيانات"],
                  "rows": [[res["label_ar"], res["geography_name_ar"], res["period"], res["value"], res["unit"], res["data_type"]]], "units": {}}
    r["sources"] = [{"title": res["source_title"], "url": res["source_url"], "date": res["accessed"]}]
    r["technical"] = {"geography_level": res["geography_level"], "geography_code": res["geography_code"], "note": res["note"]}
    return r


def _rag_answer(text, t0):
    from src import rag
    r = empty_response()
    res = rag.search_documents(text, 2)
    r["trace"].append(_trace("search_documents", {"query": text, "k": 2}, res["status"], t0))
    if res["status"] != "ok":
        r["text"] = res.get("message_ar") or "لا يوجد مقطع مناسب في الوثائق المفهرسة."
        return r
    p = res["passages"][0]
    body = re.sub(r"\s+", " ", re.sub(r"ـ{2,}", " ", p["passage"])).strip()
    r["text"] = (f"📄 من **{p['title']}** ({'صفحة ' + str(p['page']) if p['page'] else p['section']}):\n\n> "
                 + body[:600] + ("…" if len(body) > 600 else ""))
    r["sources"] = [{"title": x["citation"], "url": x["url"], "date": ""} for x in res["passages"]]
    r["technical"] = {"citations": [x["cite"] for x in res["passages"]], "scores": [x["score"] for x in res["passages"]]}
    return r


def answer(messages: list[dict], selection: dict | None = None, context: dict | None = None) -> dict:
    """Mock implementation of the H9 contract (see app/contract.py)."""
    t0 = time.time()
    context = context or {}
    text = (messages[-1]["content"] if messages else "").strip()
    try:
        radius = _radius(text)
        if selection and selection.get("type") == "point":
            r = _point_answer(selection["lon"], selection["lat"], radius or DEFAULT_RADIUS_M, t0)
        elif selection and selection.get("type") == "polygon":
            r = _area_answer(shape(selection["geometry"]), "المنطقة المرسومة", t0)
        elif selection and selection.get("type") == "school":
            r = _school_answer(selection["school_id"], t0)
        elif re.search(r"NBL-\d{4}", text):
            r = _school_answer(re.search(r"NBL-\d{4}", text).group(0), t0)
        elif radius and context.get("point"):
            r = _point_answer(*context["point"], radius, t0)
        elif any(w in text for w in ("سكان", "عدد المدارس", "إحصاء", "احصاء", "PCBS")):
            r = _pcbs_answer(text, t0)
        elif (loc := _locality_in_text(text)) is not None:
            geom = gpd.GeoSeries([loc.geometry], crs=config.CRS).to_crs(4326).iloc[0]
            r = _area_answer(geom, f"{loc.name_ar} (تجمع PCBS)", t0, SOURCES["localities"])
        elif any(w in text for w in ("ما هو", "ما هي", "ماذا يعني", "ماذا تعني", "لماذا", "كيف", "what", "how", "why")):
            r = _rag_answer(text, t0)
        else:
            r = empty_response(status="clarify")
            r["text"] = "حدّد موقعاً على الخريطة (نقطة أو مضلع)، أو اكتب اسم تجمع سكاني، أو اسأل عن مدرسة برقمها (مثل NBL-1001)."
            r["options"] = ["المدارس في بيتا", "سكان حوارة", "ماذا يعني مؤشر خطر الفيضان؟"]
    except Exception as e:  # the UI must always get a valid response
        r = empty_response(status="error")
        r["text"] = "حدث خطأ أثناء تنفيذ الطلب."
        r["trace"].append(_trace("mock_agent", {}, f"{type(e).__name__}: {e}", t0, "error"))
    r["text"] = r["text"] + "\n\n" + MOCK_NOTE
    r["technical"]["agent"] = "mock (app/mock_agent.py)"
    return r
