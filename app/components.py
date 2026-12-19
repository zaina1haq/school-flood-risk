"""Building blocks of the interface (Step 9.2): map, selection, tables, credits. No Streamlit calls here
except in the render_* functions, so the rest can be tested without a running app."""
from __future__ import annotations

import base64
import io
import json
from functools import lru_cache

import pandas as pd

from src import config  # noqa: F401  (first: PROJ paths)

import folium  # noqa: E402
import geopandas as gpd  # noqa: E402
from folium.plugins import Draw  # noqa: E402

NABLUS_CENTER = (32.22, 35.26)
FHI_COLORS = {1: "#1a9641", 2: "#a6d96a", 3: "#ffffbf", 4: "#fdae61", 5: "#d7191c"}
FHI_LABELS_AR = {1: "منخفض جداً", 2: "منخفض", 3: "متوسط", 4: "مرتفع", 5: "مرتفع جداً"}
EXAMPLES = ["المدارس ضمن 500 م من بيتا", "NBL-1001", "سكان حوارة", "عدد المدارس في نابلس",
            "ماذا يعني مؤشر خطر الفيضان؟", "المدارس حسب الفئة"]
FRESHNESS_AR = {"tomorrow": "توقع الغد", "today": "توقع لليوم (ليس الغد)", "past": "توقع مؤرشف (ليس الغد)",
                "later": "توقع ليوم لاحق (ليس الغد)"}
PROVIDER_AR = {"latest_run_at_last_check": "أحدث تشغيل عند آخر فحص", "newer_run_on_provider": "يوجد تشغيل أحدث لدى المزوّد",
               "unverified": "لم يُتحقق من المزوّد"}
WARNINGS_AR = {
    "forecast_newer_model_run_exists": "يوجد تشغيل أحدث للنموذج لهذا اليوم؛ قد يتغير التوقع بعد التحديث.",
    "forecast_newer_local_run_exists": "يوجد تشغيل محلي أحدث لنفس اليوم.",
    "forecast_archived": "هذا توقع مؤرشف وليس توقع الغد.",
    "forecast_today": "هذا توقع لليوم وليس للغد.", "forecast_later": "هذا توقع ليوم لاحق وليس للغد.",
    "partial_coverage": "البيانات لا تغطي كامل المنطقة.", "partial_nodata": "بعض الخلايا بدون بيانات (غير معروفة، ليست صفراً).",
    "more_results_not_shown": "هناك نتائج أكثر مما يعرضه الجدول.",
    "neighbourhood_partial_coverage": "البيانات لا تغطي كل الخلايا حول الموقع.",
    "outside_school_layer_coverage": "خارج تغطية طبقة المدارس (نابلس فقط).",
    "schools_outside_nablus_not_in_layer": "المدارس خارج محافظة نابلس ليست في الطبقة.",
    "some_results_outside_coverage": "بعض النتائج خارج نطاق التغطية.",
    "forecast_runs_skipped": "تم تجاهل تشغيلات توقع غير مكتملة.", "forecast_pointer_invalid": "ملف مؤشر التوقع غير صالح.",
    "documents_index_outdated": "تغيّرت بعض الوثائق بعد بناء فهرس البحث؛ قد لا تظهر آخر التعديلات.",
    "postgis_unavailable_files_used": "قاعدة البيانات غير متاحة الآن؛ استُخدمت الملفات المحلية بالقواعد نفسها.",
    "pgvector_unavailable_files_used": "قاعدة بيانات الوثائق غير متاحة الآن؛ استُخدم فهرس الملفات نفسه.",
}

CREDITS_HTML = (
    "<b>المصادر والشكر:</b> مؤشر خطر الفيضان وسعة الاحتفاظ S — د. سمير شديد (جامعة النجاح الوطنية، 2019) · "
    "توقع المطر — <a href='https://open-meteo.com' target='_blank'>Open-Meteo</a>، نموذج ECMWF IFS (CC BY 4.0) · "
    "الخريطة الأساسية © <a href='https://www.openstreetmap.org/copyright' target='_blank'>OpenStreetMap</a> contributors · "
    "المدارس — وزارة التربية والتعليم / UNICEF 2015 (HDX) · التجمعات والإحصاءات — الجهاز المركزي للإحصاء الفلسطيني · "
    "أسماء الأماكن — <a href='https://www.geonames.org' target='_blank'>GeoNames</a> (CC BY 4.0) · "
    "الحدود الإدارية — OCHA COD-AB (HDX)"
)
DISCLAIMER_AR = ("أداة فحص أولي (screening) وليست تقييماً هندسياً: لا يوجد توجيه للمياه، والمطر يومي بدون شدة. "
                 "عدم ظهور جريان لا يعني أن الموقع آمن.")

RTL_CSS = """
<style>
.stApp, .stMarkdown, .stChatMessage, [data-testid="stSidebar"], .stAlert, .stExpander,
[data-testid="stChatInput"] textarea, .stButton, .stCaption, .stRadio, .stToggle, .stSlider
{ direction: rtl; text-align: right; }
[data-testid="stDataFrame"], iframe, code, pre { direction: ltr; text-align: left; }
.selection-chip { background:#eef2ff; border:1px solid #c7d2fe; border-radius:8px; padding:4px 10px;
                  display:inline-block; margin-bottom:6px; font-size:0.9rem; }
.credits { font-size:0.8rem; color:#6b7280; border-top:1px solid #e5e7eb; padding-top:6px; margin-top:8px; }
</style>
"""


# ------------------------------------------------------------------ data for the base map

@lru_cache(maxsize=1)
def fhi_overlay() -> tuple[str, list] | None:
    """(data URI of the FHI class PNG, [[south, west], [north, east]]), built on first use by
    scripts/make_ui_overlays.py; None if the FHI class raster is not in data/processed/fhi."""
    png = config.DATA_PROCESSED / "ui" / "fhi_class_3857.png"
    meta = config.DATA_PROCESSED / "ui" / "fhi_class_3857.json"
    if not (png.exists() and meta.exists()):
        if not (config.DATA_PROCESSED / "fhi" / "wb_fhi_class.tif").exists():
            return None
        import importlib.util
        spec = importlib.util.spec_from_file_location("make_ui_overlays", config.ROOT / "scripts" / "make_ui_overlays.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.main()
    uri = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
    return uri, json.loads(meta.read_text(encoding="utf-8"))["bounds_latlon"]


@lru_cache(maxsize=1)
def schools_base() -> gpd.GeoDataFrame:
    """The 323 Nablus schools (MoE 2015) with the FHI class of their 100 m cell, EPSG:4326. Static only: the base
    map never reads forecast or screening files (AUD2-F10); rain results come from the assistant's answer."""
    from src.fhi import classify_fhi
    from src.grid import read_raster
    g = gpd.read_file(config.SCHOOLS_PRIMARY_PATH, layer=config.SCHOOLS_PRIMARY_LAYER)
    F, _ = read_raster(config.FHI_PATH)
    g["fhi_class"] = classify_fhi(F[g["row"].to_numpy(), g["col"].to_numpy()])
    g["label"] = g["name_ar"].where(g["name_ar"].notna() & (g["name_ar"] != ""), g["name_en"])
    return g[["school_id", "label", "fhi_class", "geometry"]].to_crs(4326)


@lru_cache(maxsize=1)
def nablus_boundary() -> gpd.GeoDataFrame | None:
    p = config.DATA_PROCESSED / "nablus_governorate.gpkg"
    return gpd.read_file(p)[["adm2_name", "geometry"]].to_crs(4326) if p.exists() else None


# ------------------------------------------------------------------ map

def build_map(show_fhi: bool = True, show_schools: bool = True, show_boundary: bool = True,
              selection: dict | None = None, layers: list | None = None, fhi_opacity: float = 0.55) -> folium.Map:
    m = folium.Map(location=NABLUS_CENTER, zoom_start=11, tiles=None, control_scale=True)
    folium.TileLayer("OpenStreetMap", name="OpenStreetMap",
                     attr='© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors').add_to(m)
    if show_fhi and (ov := fhi_overlay()):
        folium.raster_layers.ImageOverlay(ov[0], bounds=ov[1], opacity=fhi_opacity, name="فئات مؤشر خطر الفيضان (FHI)",
                                          attr="FHI: Shadeed (2019)").add_to(m)
    if show_boundary and (b := nablus_boundary()) is not None:
        folium.GeoJson(b.__geo_interface__, name="محافظة نابلس",
                       style_function=lambda f: {"color": "#111827", "weight": 2, "fill": False, "dashArray": "6 4"}).add_to(m)
    if show_schools:
        fg = folium.FeatureGroup(name="المدارس (نابلس)")
        for r in schools_base().itertuples():
            cls = int(r.fhi_class) if pd.notna(r.fhi_class) else 0
            folium.CircleMarker(
                (r.geometry.y, r.geometry.x), radius=4, weight=1, color="#374151",
                fill=True, fill_color=FHI_COLORS.get(cls, "#9ca3af"), fill_opacity=0.9,
                tooltip=f"{r.school_id} — {r.label}",
                popup=folium.Popup(f"<div dir='rtl'><b>{r.label}</b><br>{r.school_id}<br>"
                                   f"القابلية الثابتة (FHI): {FHI_LABELS_AR.get(cls, 'لا توجد بيانات')}</div>", max_width=260),
            ).add_to(fg)
        fg.add_to(m)
    bounds = []
    for layer in layers or []:
        bounds += add_response_layer(m, layer)
    if selection and selection.get("type") == "point":
        folium.Marker((selection["lat"], selection["lon"]), tooltip="التحديد الحالي",
                      icon=folium.Icon(color="blue", icon="map-marker", prefix="fa")).add_to(m)
    elif selection and selection.get("type") == "polygon":
        folium.GeoJson(selection["geometry"], name="التحديد الحالي",
                       style_function=lambda f: {"color": "#2563eb", "weight": 2, "fillOpacity": 0.08}).add_to(m)
    Draw(export=False, position="topleft",
         draw_options={"polyline": False, "circle": False, "circlemarker": False,
                       "marker": True, "polygon": True, "rectangle": True},
         edit_options={"edit": False, "remove": True}).add_to(m)
    folium.LayerControl(collapsed=True).add_to(m)
    if bounds:
        lats = [b[0] for b in bounds]
        lons = [b[1] for b in bounds]
        m.fit_bounds([[min(lats), min(lons)], [max(lats), max(lons)]], padding=(20, 20), max_zoom=16)
    return m


def add_response_layer(m: folium.Map, layer: dict) -> list:
    """Draw one layer of an assistant response; returns its corner points (lat, lon) for zooming."""
    gj = layer.get("geojson") or {"type": "FeatureCollection", "features": []}
    if not gj.get("features"):
        return []
    style = layer.get("style") or {}
    color = style.get("color", "#2563eb")
    fields = [f for f in layer.get("popup_fields") or [] if f in (gj["features"][0].get("properties") or {})]
    tooltip = folium.GeoJsonTooltip(fields=fields) if fields else None
    if layer.get("kind") in ("schools", "points"):
        marker = folium.CircleMarker(radius=style.get("radius", 6), color=color, weight=2, fill=True,
                                     fill_color=style.get("fill_color", color), fill_opacity=0.9)
        folium.GeoJson(gj, name=layer.get("title_ar", layer.get("id", "")), marker=marker, tooltip=tooltip).add_to(m)
    else:
        folium.GeoJson(gj, name=layer.get("title_ar", layer.get("id", "")), tooltip=tooltip,
                       style_function=lambda f, c=color, s=style: {"color": c, "weight": s.get("weight", 2),
                                                                   "fillColor": s.get("fill_color", c), "fillOpacity": 0.1}).add_to(m)
    b = gpd.GeoDataFrame.from_features(gj["features"]).total_bounds  # minx, miny, maxx, maxy
    return [(b[1], b[0]), (b[3], b[2])]


# ------------------------------------------------------------------ selection from the map

def _drawing_selection(drawing: dict | None) -> dict | None:
    g = (drawing or {}).get("geometry")
    if not g:
        return None
    if g["type"] == "Point":
        return {"type": "point", "lon": round(g["coordinates"][0], 6), "lat": round(g["coordinates"][1], 6)}
    if g["type"] in ("Polygon", "MultiPolygon"):
        return {"type": "polygon", "geometry": g}
    return None


def map_signature(state: dict | None) -> dict:
    """What the map returned, reduced to the parts that matter (to notice when something NEW was picked)."""
    state = state or {}
    return {"drawing": _drawing_selection(state.get("last_active_drawing")),
            "object": state.get("last_object_clicked"), "click": state.get("last_clicked")}


def selection_from_map(state: dict | None, previous: dict | None = None) -> dict | None:
    """Turn what streamlit-folium returned into a contract selection (or None when nothing new was picked).

    Priority: a shape drawn with the Draw tool (marker -> point, polygon/rectangle -> polygon), then a click on a
    school marker (-> school), then a plain click on the map (-> point). `previous` is the map_signature of the
    state that was already handled.
    """
    if not state:
        return None
    now, previous = map_signature(state), previous or {}
    if now["drawing"] and now["drawing"] != previous.get("drawing"):
        return now["drawing"]
    if now["object"] and now["object"] != previous.get("object"):
        sid = nearest_school(now["object"]["lng"], now["object"]["lat"])
        if sid:
            return {"type": "school", "school_id": sid}
    if now["click"] and now["click"] != previous.get("click"):
        return {"type": "point", "lon": round(now["click"]["lng"], 6), "lat": round(now["click"]["lat"], 6)}
    return None


def nearest_school(lon: float, lat: float, tol_m: float = 30.0) -> str | None:
    g = schools_base().to_crs(config.CRS)
    from shapely.geometry import Point
    pt = gpd.GeoSeries([Point(lon, lat)], crs=4326).to_crs(config.CRS).iloc[0]
    d = g.distance(pt)
    return str(g.loc[d.idxmin(), "school_id"]) if len(d) and d.min() <= tol_m else None


def describe_selection(sel: dict | None) -> str:
    if not sel:
        return "لا يوجد تحديد على الخريطة"
    if sel["type"] == "point":
        return f"📍 نقطة: {sel['lat']:.5f}، {sel['lon']:.5f}"
    if sel["type"] == "polygon":
        from shapely.geometry import shape
        a = gpd.GeoSeries([shape(sel["geometry"])], crs=4326).to_crs(config.CRS).area.iloc[0] / 1e6
        return f"🔷 مضلع: {a:.2f} كم²"
    if sel["type"] == "school":
        return f"🏫 مدرسة: {sel['school_id']}"
    return str(sel)


# ------------------------------------------------------------------ tables

def table_frame(table: dict | None) -> pd.DataFrame | None:
    if not table or not table.get("columns"):
        return None
    return pd.DataFrame(table.get("rows") or [], columns=table["columns"])


def csv_bytes(df: pd.DataFrame) -> bytes:
    """UTF-8 with BOM so Excel opens Arabic text correctly."""
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8-sig")


def trace_frame(trace: list) -> pd.DataFrame:
    rows = [{"#": i + 1, "tool": t.get("tool"), "arguments": json.dumps(t.get("arguments"), ensure_ascii=False),
             "result": t.get("result_summary"), "status": t.get("status"), "ms": t.get("duration_ms")}
            for i, t in enumerate(trace or [])]
    return pd.DataFrame(rows, columns=["#", "tool", "arguments", "result", "status", "ms"])


# ------------------------------------------------------------------ rain and warnings of a response

def forecast_badge(technical: dict) -> str | None:
    """One line about the rain used by an answer, from technical.forecast / technical.scenario (never from files)."""
    sc = technical.get("scenario")
    if sc:
        return f"🧪 سيناريو افتراضي — ليس توقعاً: {sc.get('scenario_mm')} مم على كل الخلايا"
    fc = technical.get("forecast")
    if not fc:
        return None
    prov = (fc.get("provider") or {}).get("status")
    parts = [f"🌧️ {FRESHNESS_AR.get(fc.get('freshness_status'), fc.get('freshness_status'))}: {fc.get('forecast_day')}",
             f"تشغيل النموذج {fc.get('model_run_utc')}"]
    if fc.get("published_utc"):
        parts.append(f"نُشر {fc['published_utc']}")
    if fc.get("model_age_hours") is not None:
        parts.append(f"عمره {fc['model_age_hours']} ساعة")
    if prov:
        parts.append(PROVIDER_AR.get(prov, prov))
    return " · ".join(parts)


def warning_notes(technical: dict) -> list[str]:
    return [WARNINGS_AR[w] for w in technical.get("warnings") or [] if w in WARNINGS_AR]


SELECTION_AR = {"postgis": "قاعدة البيانات PostGIS", "files": "الملفات المحلية"}


def school_selection_notes(technical: dict) -> list[str]:
    """One line per tool that selected schools: which store did it (PostGIS or the files) and why a fallback happened.
    Reads technical.results[*].technical.school_selection (agent) or technical.mcp_technical.school_selection (test assistant)."""
    found = [(x.get("tool"), (x.get("technical") or {}).get("school_selection")) for x in technical.get("results") or []
             if isinstance(x, dict)]
    found.append((None, (technical.get("mcp_technical") or {}).get("school_selection")))
    out = []
    for tool, s in found:
        if not isinstance(s, dict) or not s.get("used"):
            continue
        line = f"اختيار المدارس: {SELECTION_AR.get(s['used'], s['used'])}"
        if s.get("predicate"):
            line += f" ({s['predicate']})"
        if s.get("fallback_reason"):
            line += f" — طُلبت قاعدة البيانات ولم تُستخدم: {s['fallback_reason']}"
        out.append(f"{tool}: {line}" if tool else line)
    return list(dict.fromkeys(out))


DOC_STORE_AR = {"pgvector": "قاعدة البيانات (pgvector)", "files": "ملفات الفهرس"}


def document_store_notes(technical: dict) -> list[str]:
    """One line when the documents were searched: from pgvector or from the index files, and why a fallback happened.
    Reads technical.results[*].technical.index.store (agent) or technical.mcp_technical.index.store (test assistant)."""
    found = [(x.get("technical") or {}).get("index") for x in technical.get("results") or [] if isinstance(x, dict)]
    found.append((technical.get("mcp_technical") or {}).get("index"))
    out = []
    for idx in found:
        s = (idx or {}).get("store") if isinstance(idx, dict) else None
        if not isinstance(s, dict) or not s.get("used"):
            continue
        line = f"البحث في الوثائق: {DOC_STORE_AR.get(s['used'], s['used'])}"
        if s.get("fallback_reason"):
            line += f" — طُلبت قاعدة البيانات ولم تُستخدم: {s['fallback_reason']}"
        out.append(line)
    return list(dict.fromkeys(out))


def split_limitations(limitations: list, keys: list | None) -> tuple[list, list]:
    """(mandatory sentences shown as warnings, the others), using technical.limitation_keys when given."""
    from app.contract import MANDATORY_LIMITATIONS
    if not keys or len(keys) != len(limitations):
        return limitations[:1], limitations[1:]
    must = [t for t, k in zip(limitations, keys) if k in MANDATORY_LIMITATIONS]
    rest = [t for t, k in zip(limitations, keys) if k not in MANDATORY_LIMITATIONS]
    return must, rest
