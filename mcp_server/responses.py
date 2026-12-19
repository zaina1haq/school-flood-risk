"""One result format for every MCP tool (MCP Part A, step A1).

Why one format
--------------
- The course brief asks for "structured results with units, sources, and feature geometries".
- Our users are not GIS experts, so every result has a short `simple` block (what a parent or
  teacher needs) and a `technical` block (raw values, cells, CRS, run ids) that the website can
  show in an expandable "technical details" panel.
- Limitations, the disclaimer and the source credits come from ONE place (this file), so two
  tools can never describe the same limitation differently.

Result (success):
    {
      "ok": true, "tool": "...", "query": {...normalised inputs, reusable for follow-ups...},
      "simple": {...}, "technical": {...},
      "units": {field: unit}, "fields": {field: plain EN/AR description},
      "warnings": [codes], "limitations": [{key, en, ar}], "disclaimer": {en, ar},
      "sources": [{key, name, licence, date, url}], "crs": {...}, "geometry": GeoJSON | null
    }
Result (failure):
    {"ok": false, "tool": "...", "query": {...}, "error": {"code", "message_en", "message_ar",
     "candidates"?, "details"?}, "disclaimer": {...}}

Scientific rules enforced here (T10, T13, METHODOLOGY "Wording rules"):
- static susceptibility (FHI) and modelled runoff are separate blocks, never combined;
- every result carries the disclaimer: screening only, not an official warning, zero modelled
  runoff is not a guarantee of safety, a high FHI class does not mean a flood on a given day.
"""
from __future__ import annotations

import math
from datetime import date, datetime

import numpy as np

from src import config
from mcp_server.glossary import describe

SCHEMA_VERSION = "1.0"

# ---------------------------------------------------------------------------------------
# Error codes (the only codes a tool may return; the agent turns them into one question or
# one clear sentence). Tests check that every error uses one of these.
ERROR_CODES = {
    "invalid_input": "An input value is missing, of the wrong type or outside its allowed range.",
    "unknown_place": "No place in the local gazetteer matches the name.",
    "ambiguous_place": "Several places match; the user must choose one of the candidates.",
    "needs_radius": "The place is a named point without a boundary; a distance must be given.",
    "outside_coverage": "The location or area lies outside the data coverage.",
    "no_data": "The location lies in a cell without data (NoData is never shown as 0).",
    "no_forecast": "No forecast for the requested day is available.",
    "no_results": "The query is valid but finds nothing (e.g. no school within the distance).",
    "too_large": "The requested output is larger than the allowed limit.",
    "data_unavailable": "A required local dataset is missing on this machine.",
    "internal_error": "An unexpected failure inside the tool; no result was produced (the details "
                      "are kept out of the answer). Not a data gap and not 'no flood'.",
    "incompatible_geography": "The statistic is not published for this kind of geography (e.g. a drawn area, or a "
                              "level PCBS does not publish); values are never divided or moved between geographies.",
}

# ---------------------------------------------------------------------------------------
# Limitations (from docs/METHODOLOGY.md §3.4, §5, and the team decisions). Tools list keys.
LIMITATIONS = {
    "static_vs_forecast": {
        "en": "The flood susceptibility class (FHI) describes the place in general; it does not "
              "say that a flood will happen on a given day. The modelled runoff describes one "
              "day's forecast or scenario. The two are shown side by side and never combined.",
        "ar": "فئة القابلية للفيضان تصف المكان بشكل عام ولا تعني أن فيضانًا سيحدث في يوم محدد. "
              "أما الجريان المحسوب فيصف توقع يوم واحد أو سيناريو. يُعرضان جنبًا إلى جنب ولا يُدمجان."},
    "rain_9km": {
        "en": "Forecast rain comes from a global model with cells of about 9 km; every 100 m cell "
              "inside one model cell gets the same rain. Local heavy showers can be missed.",
        "ar": "يأتي توقع المطر من نموذج عالمي بخلايا تقارب 9 كم، فتأخذ كل خلية 100 م داخلها نفس "
              "كمية المطر، وقد لا تظهر الزخات المحلية الغزيرة."},
    "no_intensity": {
        "en": "Rain is a daily total; short intense bursts within the day are not represented.",
        "ar": "المطر مجموع يومي، ولا تظهر الزخات القصيرة الشديدة خلال اليوم."},
    "single_run": {
        "en": "One deterministic forecast run is used (no ensemble), so forecast uncertainty is "
              "not quantified.",
        "ar": "يُستخدم تشغيل واحد للنموذج الجوي (بدون مجموعة توقعات)، فلا تُقاس درجة عدم اليقين."},
    "no_routing": {
        "en": "Runoff is computed cell by cell; water flowing from upslope, wadis or streets "
              "towards a place is not modelled (no routing, decision T15).",
        "ar": "يُحسب الجريان لكل خلية وحدها، ولا يُنمذج الماء القادم من المرتفعات أو الأودية "
              "أو الشوارع نحو المكان (لا توجيه للجريان)."},
    "no_drainage": {
        "en": "Urban drainage systems are not represented.",
        "ar": "شبكات تصريف مياه الأمطار في المدن غير ممثلة."},
    "dry_soil_S": {
        "en": "Soil storage S is fixed and given for dry conditions; wet soil after earlier rain "
              "would produce more runoff than modelled.",
        "ar": "قدرة التربة على الحجز ثابتة ومحسوبة لظروف جافة؛ التربة المبتلة بعد أمطار سابقة "
              "تنتج جريانًا أكثر مما يحسبه النموذج."},
    "not_validated": {
        "en": "The results have not been validated against observed floods.",
        "ar": "لم يتم التحقق من النتائج بمقارنتها بفيضانات حدثت فعلًا."},
    "cell_100m": {
        "en": "Results use 100 m grid cells: a cell belongs to an area when its centre lies inside "
              "it, so areas are multiples of 1 hectare (10 dunums) and small areas are approximate.",
        "ar": "تستخدم النتائج خلايا شبكة 100 م: تُحسب الخلية ضمن المنطقة إذا وقع مركزها داخلها، "
              "لذا المساحات مضاعفات الهكتار (10 دونمات) والمناطق الصغيرة تقريبية."},
    "schools_2015_nablus": {
        "en": "The school layer is the Ministry of Education / UNICEF list of 2015 and covers "
              "Nablus Governorate only (323 schools); newer and some private schools are missing.",
        "ar": "طبقة المدارس هي قائمة وزارة التربية واليونيسف لعام 2015 وتغطي محافظة نابلس فقط "
              "(323 مدرسة)؛ المدارس الأحدث وبعض المدارس الخاصة غير موجودة."},
    "school_point": {
        "en": "A school is represented by one point from the Ministry list, not by its building "
              "or grounds; distances are straight-line distances from that point.",
        "ar": "تمثَّل المدرسة بنقطة واحدة من قائمة الوزارة وليس بمبناها أو ساحتها؛ والمسافات "
              "مستقيمة من تلك النقطة."},
    "named_points": {
        "en": "Cities, towns and villages are used as points: a GeoNames point, or for some localities a "
              "representative point inside the PCBS locality boundary (not the town centre). Their boundaries "
              "are not used as analysis areas, so a distance is needed.",
        "ar": "تُستخدم المدن والبلدات والقرى كنقاط: نقطة من GeoNames، أو لبعض التجمعات نقطة تمثيلية داخل حدود "
              "التجمع حسب الجهاز المركزي للإحصاء (وليست مركز البلدة). لا تُستخدم حدودها كمناطق للتحليل، لذا تلزم مسافة."},
    "scenario_hypothetical": {
        "en": "This is a hypothetical scenario: the same rain on every cell. It is not a forecast.",
        "ar": "هذا سيناريو افتراضي: نفس كمية المطر على كل الخلايا. ليس توقعًا جويًا."},
    "pcbs_published_level": {
        "en": "PCBS values are given only for the geography and period PCBS published them for. They are never "
              "divided among schools or places, summed into other areas, or moved to another geography.",
        "ar": "تُعطى قيم الجهاز المركزي للإحصاء فقط للوحدة والفترة التي نُشرت لها، ولا تُقسّم على المدارس أو الأماكن "
              "ولا تُجمع لمناطق أخرى ولا تُنقل إلى وحدة أخرى."},
    "documents_limited": {
        "en": "Passages come from a small set of indexed documents (10). An answer must quote them with their "
              "citation; a question they do not cover gets no citation rather than a weak one.",
        "ar": "المقاطع مأخوذة من مجموعة صغيرة من الوثائق المفهرسة (10). يجب الاستشهاد بها مع مصدرها؛ والسؤال الذي لا "
              "تغطيه لا يحصل على استشهاد بدلًا من استشهاد ضعيف."},
    "provider_run_unverified": {
        "en": "Whether the weather provider has published a newer model run than this one could not be verified "
              "(the automatic refresh has not reached Open-Meteo). The forecast shown is the newest one validated "
              "on this machine.",
        "ar": "تعذّر التحقق مما إذا كان مزوّد الطقس قد نشر تشغيلًا أحدث للنموذج (لم يصل التحديث التلقائي إلى "
              "Open-Meteo). التوقع المعروض هو الأحدث الذي تم التحقق منه على هذا الجهاز."},
    "archived_forecast": {
        "en": "This forecast is for a past day (archived). It is shown only because it was "
              "requested explicitly; it is not tomorrow's forecast.",
        "ar": "هذا التوقع ليوم مضى (مؤرشف)، ويُعرض فقط لأنه طُلب صراحة؛ ليس توقع الغد."},
}

DISCLAIMER = {
    "en": "Screening information only, not an official flood warning. No modelled runoff does not "
          "guarantee safety, and a high flood susceptibility class does not mean a flood will "
          "happen on a given day. Follow official civil-defence and Ministry instructions.",
    "ar": "معلومات للفحص الأولي فقط وليست إنذارًا رسميًا بالفيضان. عدم وجود جريان محسوب لا يضمن "
          "السلامة، وارتفاع فئة القابلية للفيضان لا يعني أن فيضانًا سيحدث في يوم محدد. "
          "اتبعوا تعليمات الدفاع المدني ووزارة التربية الرسمية.",
}

# ---------------------------------------------------------------------------------------
# Source credits (licences and dates as recorded in docs/DATA_SOURCES.md).
SOURCES = {
    "fhi": {"name": "Flood Hazard Index raster (Shadeed 2019), given by Dr. Sameer Shadeed",
            "licence": "given for the course project", "date": "2019", "url": None},
    "S": {"name": "Potential maximum retention S (SCS-CN study, Shadeed 2010), given by Dr. Sameer Shadeed",
          "licence": "given for the course project", "date": "2010", "url": None},
    "forecast": {"name": config.RAIN_ATTRIBUTION, "licence": "CC BY 4.0",
                 "date": None, "url": "https://open-meteo.com"},
    "codab": {"name": "OCHA COD-AB administrative boundaries, State of Palestine (version 1, valid from 2023-10-19)",
              "licence": "HDX, public", "date": "2026-12-11 download",
              "url": "https://data.humdata.org/dataset/cod-ab-pse"},
    "moe_schools": {"name": "Ministry of Education / UNICEF West Bank schools (2015)",
                    "licence": "HDX, public", "date": "2015 (downloaded 2026-12-11)",
                    "url": "https://data.humdata.org/dataset/0306a338-951c-45ec-a9b1-184a0f099d05"},
    "geonames": {"name": "GeoNames gazetteer, Palestine (PS)", "licence": "CC BY 4.0",
                 "date": None, "url": "https://www.geonames.org"},
    "pcbs_localities": {"name": "PCBS Spatial Data Download Hub: Localities Palestine (locality polygons, item "
                                "409614954a094c43ab5074ffa37bee3d, data last edited 2023-09-05)",
                        "licence": "no licence stated by PCBS: cited for course use, not redistributed",
                        "date": "downloaded 2026-12-14",
                        "url": "https://geospatial-file-download-center-pcbs.hub.arcgis.com"},
    "osm": {"name": "© OpenStreetMap contributors (landmarks, campuses and some Arabic place names)",
            "licence": "ODbL 1.0", "date": "2026-12-16", "url": "https://www.openstreetmap.org/copyright"},
    "scs_cn": {"name": "SCS-CN runoff equation (NRCS NEH 630 Ch. 10), Ia = 0.2 S",
               "licence": "public method", "date": None, "url": None},
}

CRS_INFO = {"analysis": config.CRS, "analysis_name": "Palestine 1923 / Palestine Grid (metres)",
            "geometry_output": "EPSG:4326 (longitude, latitude; GeoJSON)"}


# ---------------------------------------------------------------------------------------
# Display of runoff depths in simple outputs (finding F07, approved 15 Dec). PRESENTATION ONLY:
# no new threshold. A positive Q below the display precision is shown as "< 0.001 mm" instead of
# being rounded to 0; technical outputs keep the full-precision value. Q = 0 stays "0 mm".
MM_DISPLAY_DECIMALS = 3
MM_DISPLAY_MIN = 10.0 ** -MM_DISPLAY_DECIMALS


def mm_value(q):
    """Number for a simple output: rounded to 3 decimals, but a positive value is never rounded to 0."""
    if q is None:
        return None
    q = float(q)
    if math.isnan(q) or math.isinf(q):
        return None
    if 0 < q < MM_DISPLAY_MIN:
        return q
    return round(q, MM_DISPLAY_DECIMALS)


def mm_display(q, lang: str = "en"):
    """Text for a simple output: '0 mm', '< 0.001 mm', '25.289 mm' (Arabic: 'مم'); None for NoData."""
    v = mm_value(q)
    if v is None:
        return None
    unit = "mm" if lang == "en" else "مم"
    if 0 < v < MM_DISPLAY_MIN:
        return f"< {MM_DISPLAY_MIN:.{MM_DISPLAY_DECIMALS}f} {unit}"
    return f"{v:g} {unit}"


# ---------------------------------------------------------------------------------------
def clean(v):
    """Make a value JSON-safe: numpy -> Python, NaN/inf -> None, dates -> ISO text."""
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, np.ndarray):
        return [clean(x) for x in v.tolist()]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    return v


def public_path(path) -> str:
    """Path as shown to a client (F10.12): relative to the project folder, never the user's home path."""
    from pathlib import Path
    p = Path(path)
    try:
        return p.resolve().relative_to(config.ROOT).as_posix()
    except (ValueError, OSError):
        return p.name


def source(key: str, date_override: str | None = None) -> dict:
    s = dict(SOURCES[key])
    if date_override:
        s["date"] = date_override
    return {"key": key, **s}


def ok(tool: str, query: dict, simple: dict, technical: dict, *, units: dict | None = None,
       fields=(), warnings=(), limitations=(), sources=(), geometry=None) -> dict:
    """Build a success result. `limitations` are keys of LIMITATIONS; `sources` are dicts from source()."""
    unknown = [k for k in limitations if k not in LIMITATIONS]
    if unknown:
        raise KeyError(f"unknown limitation keys: {unknown}")
    return clean({
        "ok": True, "tool": tool, "schema_version": SCHEMA_VERSION, "query": query,
        "simple": simple, "technical": technical,
        "units": units or {}, "fields": describe(fields),
        "warnings": list(dict.fromkeys(warnings)),
        "limitations": [{"key": k, **LIMITATIONS[k]} for k in dict.fromkeys(limitations)],
        "disclaimer": DISCLAIMER, "sources": list(sources), "crs": CRS_INFO, "geometry": geometry,
    })


def error(tool: str, code: str, message_en: str, message_ar: str, *, query: dict | None = None,
          candidates=None, details=None) -> dict:
    """Build a failure result with one of ERROR_CODES (raises if the code is unknown)."""
    if code not in ERROR_CODES:
        raise KeyError(f"unknown error code {code!r}")
    err = {"code": code, "meaning": ERROR_CODES[code], "message_en": message_en, "message_ar": message_ar}
    if candidates is not None:
        err["candidates"] = candidates
    if details is not None:
        err["details"] = details
    return clean({"ok": False, "tool": tool, "schema_version": SCHEMA_VERSION, "query": query or {},
                  "error": err, "disclaimer": DISCLAIMER})
