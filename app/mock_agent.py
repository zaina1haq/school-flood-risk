"""Test assistant for the interface until the real agent is connected.

It follows the interface contract (app/contract.py, docs/INTERFACE_CONTRACT.md) and gets every number from the
project's 13 read-only MCP tools (mcp_server), called in-process. It has no language model: fixed rules turn a
question and a map selection into tool calls. It never selects forecast files, never picks a radius or a rain
amount for the user, and never combines the FHI class with runoff. Every answer says that it is this test
assistant.

The real agent starts the server over stdio with env=src.model_cache.client_env(); in-process calls need no
client environment.
"""
from __future__ import annotations

import json
import re
import time

from src import config  # noqa: F401  (first: PROJ paths)

from mcp_server import server as mcp  # noqa: E402

from app.contract import MAX_OPTIONS, MAX_TABLE_ROWS, empty_response  # noqa: E402

MOCK_NOTE = ("⚙️ مساعد تجريبي (قواعد ثابتة، بدون نموذج لغوي) يستدعي أدوات MCP الحقيقية — للاختبار فقط "
             "إلى أن يُربط المساعد النهائي.")
TOOLS = {name: getattr(mcp, name) for name in mcp.TOOL_NAMES}

# Sentences the contract makes mandatory (interface contract §5 item 5).
NO_RUNOFF_NOT_SAFE = "عدم وجود جريان في النموذج ليس ضماناً للسلامة"
SCENARIO_LABEL = "سيناريو افتراضي — ليس توقعاً"
STATUS_AR = {"runoff_at_school": "جريان محسوب عند المدرسة", "runoff_nearby": "جريان محسوب قريباً (ضمن 500 م)",
             "no_modelled_runoff": "لا جريان محسوب (ليس ضماناً للسلامة)", "insufficient_data": "بيانات غير كافية"}
CLASS_AR = {"Very low": "منخفضة جداً", "Low": "منخفضة", "Medium": "متوسطة", "High": "مرتفعة", "Very high": "مرتفعة جداً"}
GROUP_BY = {"fhi_class": ("الفئة", "فئة", "القابلية"), "runoff_status": ("حالة الجريان", "الجريان"),
            "directorate": ("المديرية", "مديرية"), "authority": ("الجهة", "السلطة", "الإشراف", "الاشراف"),
            "locality": ("التجمع", "التجمعات", "البلدة", "القرية")}
RADIUS_OPTIONS = ["ضمن 250 م", "ضمن 500 م", "ضمن 1 كم"]
STOP = set("""المدارس مدارس مدرسة المدرسة في حول ضمن قرب بالقرب من عند على شو ما ماذا هي هو الوضع وضع خطر فيضان الفيضان
جريان الجريان بكرة بكرا غدا غداً غدًا سيناريو افتراضي مطر المطر مم ملم ملليمتر متر م كم كيلو كيلومتر عدد حسب لكل توزيع
أعطني اعطني اعرض اظهر أظهر بدي ابغى وين هل كيف مساحة مساحات فئات القابلية حجم المنطقة هنا غير غيّر إلى الى خلي اجعل
بدل بدّل آخر اخر توقع التوقع مؤرشف المؤرشف سكان السكان تعداد ضمن لو
the schools school in near around within of at show me what is are""".split())
NO_RAIN_TOOLS = ("search_documents", "pcbs_indicator", "list_layers", "describe_layer", "search_places",
                 "resolve_study_area", "area_by_class")


# ------------------------------------------------------------------ tool calls and trace

def _safe_args(args: dict) -> dict:
    out = {}
    for k, v in args.items():
        if k == "area" and isinstance(v, dict) and v.get("type") == "polygon":
            out[k] = {"type": "polygon", "geojson": "<polygon from the map>", "crs": v.get("crs")}
        else:
            out[k] = v
    return out


def _summary(r: dict) -> str:
    if not r.get("ok"):
        return f"{r['error']['code']}: {r['error'].get('message_en', '')}"[:200]
    s = r.get("simple") or {}
    bits = [f"{k}={s[k]}" for k in ("resolution", "n_schools", "n_passages", "value", "area_km2") if k in s]
    g = s.get("group") or {}
    if "schools_found" in g:
        bits.append(f"schools_found={g['schools_found']}, shown={g['schools_shown']}")
    if r.get("warnings"):
        bits.append("warnings: " + ", ".join(r["warnings"]))
    return "; ".join(bits) or "ok"


def call(trace: list, tool: str, **args) -> dict:
    t0 = time.time()
    r = TOOLS[tool](**args)
    trace.append({"tool": tool, "arguments": _safe_args(args), "status": "ok" if r.get("ok") else r["error"]["code"],
                  "result_summary": _summary(r), "duration_ms": int((time.time() - t0) * 1000)})
    return r


# ------------------------------------------------------------------ reading the question

def _digits(t: str) -> str:
    return t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))


def parse(text: str) -> dict:
    t = re.sub(r"[\u064B-\u0652\u0640]", "", _digits(text or "")).strip()
    q: dict = {"text": t}
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(مم|ملم|ملليمتر|mm)(?=\s|$|[؟?.,،)])", t)
    if m:
        q["scenario_mm"] = float(m.group(1).replace(",", "."))
        t = t.replace(m.group(0), " ")
    m = re.search(r"(\d{4}-\d{2}-\d{2})", t)
    if m:
        q["forecast_date"] = m.group(1)
        t = t.replace(m.group(0), " ")
    if re.search(r"بدون مطر|القابلية فقط|الثابتة فقط|FHI فقط", t):
        q["rain_none"] = True
    if re.search(r"توقع الغد|توقع بكرا|توقع بكرة|التوقع الحالي", t):
        q["forecast_tomorrow"] = True
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(كم|كيلو|km)(?=\s|$|[؟?.,،])", t)
    if m:
        q["radius_m"] = float(m.group(1).replace(",", ".")) * 1000
        t = t.replace(m.group(0), " ")
    else:
        m = re.search(r"(\d+)\s*(م|متر|أمتار|m)(?=\s|$|[؟?.,،])", t)
        if m:
            q["radius_m"] = float(m.group(1))
            t = t.replace(m.group(0), " ")
    m = re.search(r"NBL-\d{4}", t, flags=re.I)
    if m:
        q["school_id"] = m.group(0).upper()
        t = t.replace(m.group(0), " ")
    q["wants_schools"] = bool(re.search(r"مدارس|المدارس|مدرسة|schools?", t))
    q["wants_classes"] = bool(re.search(r"مساحة|مساحات|فئات", t))
    q["wants_runoff_area"] = bool(re.search(r"حجم الجريان|الجريان في المنطقة|جريان المنطقة", t))
    if re.search(r"حسب|لكل|توزيع", t):
        for key, words in GROUP_BY.items():
            if any(w in t for w in words):
                q["group_by"] = key
                break
    if re.search(r"سكان|السكان|population", t):
        q["pcbs"] = "population_census"
    elif re.search(r"عدد المدارس|الإحصاء|الاحصاء|PCBS", t) and not q.get("group_by"):
        q["pcbs"] = "schools_all_authorities"
    if re.search(r"^(ما هو|ما هي|ما معنى|ماذا يعني|ماذا تعني|ما المقصود|لماذا|ليش|كيف|اشرح|what|why|how|explain)", t, flags=re.I):
        q["docs"] = True
    words = [w for w in re.split(r"[\s،,؟?.!:()]+", t) if w and w not in STOP and not re.fullmatch(r"[\d.]+", w)]
    words = [w for w in (re.sub(r"^(ب|ل|و)(?=ال)", "", w) for w in words) if w not in STOP]
    q["place_phrase"] = " ".join(words).strip()
    return q


def _rain(q: dict, context: dict, allow_none: bool, follow_up: bool = False) -> dict:
    """Rain arguments: explicit in the question; for a follow-up, those of the previous answer; else tomorrow's
    forecast. A new question never inherits a scenario silently."""
    if q.get("scenario_mm") is not None:
        return {"rain_mode": "scenario", "scenario_mm": q["scenario_mm"]}
    if q.get("forecast_date"):
        return {"rain_mode": "forecast", "forecast_date": q["forecast_date"]}
    if q.get("rain_none") and allow_none:
        return {"rain_mode": "none"}
    if q.get("forecast_tomorrow"):
        return {"rain_mode": "forecast"}
    prev = (context.get("rain") or {}) if follow_up else {}
    if prev and (prev.get("rain_mode") != "none" or allow_none):
        return dict(prev)
    return {"rain_mode": "forecast"}


# ------------------------------------------------------------------ turning a tool result into a response

def _layers(r: dict) -> list:
    g = r.get("geometry")
    if not g or not g.get("features"):
        return []
    style = {"area": ("study_area", "#2563eb"), "search_circle": ("study_area", "#2563eb"),
             "query_point": ("points", "#111827"), "cell_100m": ("polygons", "#0f766e"),
             "school": ("schools", "#7c3aed"), "fhi_class": ("polygons", "#b45309"),
             "runoff_cells": ("polygons", "#0369a1")}
    title = {"area": "منطقة الدراسة", "search_circle": "دائرة البحث", "query_point": "النقطة", "cell_100m": "خلية 100 م",
             "school": "المدارس", "fhi_class": "فئات القابلية", "runoff_cells": "خلايا فيها جريان محسوب"}
    by_role: dict = {}
    for f in g["features"]:
        by_role.setdefault((f.get("properties") or {}).get("role"), []).append(f)
    out = []
    for role, feats in by_role.items():
        kind, color = style.get(role, ("points" if feats[0]["geometry"]["type"] == "Point" else "polygons", "#2563eb"))
        props = sorted({k for f in feats for k in (f.get("properties") or {}) if k != "role"})
        out.append({"id": role or "result", "title_ar": title.get(role, "النتيجة"), "kind": kind,
                    "geojson": {"type": "FeatureCollection", "features": feats},
                    "style": {"color": color, "fill_color": color, "radius": 6 if kind == "schools" else 5, "weight": 2},
                    "popup_fields": [p for p in ("name_ar", "name_en", "school_id", "class_ar", "status_ar", "fhi_class",
                                                 "distance_m", "label_ar") if p in props][:5]})
    return out


def _rain_line(r: dict) -> str:
    rs = (r.get("simple") or {}).get("rain_source") or {}
    if not rs:
        return ""
    if rs.get("mode") == "scenario":
        return f"**{SCENARIO_LABEL}:** {rs.get('rain_mm'):g} مم من المطر على كل الخلايا."
    if rs.get("is_tomorrow"):
        return (f"🌧️ توقع المطر للغد **{rs.get('forecast_day')}** (تشغيل ECMWF IFS {rs.get('model_run_utc')}، "
                f"عمره {rs.get('model_age_hours')} ساعة).")
    return f"⚠️ **{rs.get('label_ar')}** — ليس توقع الغد."


def _forecast_block(r: dict) -> dict | None:
    rain = (r.get("technical") or {}).get("rain") or {}
    fr = rain.get("forecast_freshness")
    if rain.get("mode") != "forecast" or not fr:
        return None
    keys = ("forecast_day", "targets_tomorrow", "freshness_status", "model_run_utc", "published_utc", "model_age_hours",
            "provider", "last_successful_refresh", "refresh_status", "provenance_schema")
    out = {"rain_mode": "forecast", "run_id": rain.get("run_id")}
    out.update({k: fr.get(k) for k in keys})
    return out


def _fmt(v):
    return "—" if v is None else v


def _status_ar(code: str | None) -> str:
    return STATUS_AR.get(code, "—") if code else "—"


def _school_table(schools: list, with_distance: bool) -> dict:
    cols = ["school_id", "اسم المدرسة"] + (["المسافة (م)"] if with_distance else []) + \
        ["فئة القابلية (FHI)", "حالة الجريان", "الجريان عند المدرسة"]
    rows = []
    for s in schools[:MAX_TABLE_ROWS]:
        row = [s.get("school_id"), s.get("name_ar") or s.get("name_en")]
        if with_distance:
            row.append(s.get("distance_m"))
        row += [s.get("class_ar"), _status_ar(s.get("runoff_status")), s.get("runoff_display", "—")]
        rows.append(row)
    return {"title_ar": "المدارس", "columns": cols, "rows": rows,
            "units": {"المسافة (م)": "m (straight line, EPSG:28191)", "الجريان عند المدرسة": "mm"}}


def _counts(d: dict, labels: dict) -> str:
    return "، ".join(f"{labels.get(k, k)} {v}" for k, v in (d or {}).items() if v)


def _text_and_table(tool: str, r: dict) -> tuple[str, dict | None]:
    s = r.get("simple") or {}
    if tool == "point_query":
        st, mr = s.get("static_susceptibility") or {}, s.get("modelled_runoff") or {}
        part1 = f"الفئة **{st.get('class_ar')}** (FHI = {st.get('fhi')})" if st.get("fhi_class") else "لا توجد بيانات FHI لهذه الخلية"
        part2 = (f"{mr.get('status_ar')}<br>المطر {_fmt(mr.get('rain_mm'))} مم · الفاقد الأولي قبل بدء الجريان (Ia) "
                 f"{_fmt(mr.get('soil_holds_first_mm'))} مم · الجريان {mr.get('runoff_display_ar', '—')}") if mr else "—"
        text = (f"📍 {s.get('place_ar')}\n\n| الجزء 1 — القابلية الثابتة للفيضان | الجزء 2 — الجريان المحسوب |\n|---|---|\n"
                f"| {part1} | {part2} |\n\n{s.get('shown_separately_ar', '')}")
        return text, None
    if tool == "school_profile":
        p1, p2 = s.get("part1_static_susceptibility") or {}, s.get("part2_modelled_runoff")
        loc = s.get("pcbs_locality") or {}
        part2 = (f"{p2.get('status_ar')}<br>المطر {p2.get('rain_mm')} مم · الفاقد الأولي قبل بدء الجريان (Ia) {p2.get('soil_holds_first_mm')} مم · "
                 f"الجريان {p2.get('runoff_display_ar')}<br>ضمن 500 م: {p2['within_500m']['pct_cells_with_runoff']}٪ من الخلايا "
                 f"فيها جريان" if p2 else (s.get("part2_note_ar") or "لم يُطلب مطر"))
        text = (f"🏫 **{s.get('name_ar') or s.get('name_en')}** ({s.get('school_id')}) — {s.get('directorate')}، "
                f"{loc.get('name_ar') or s.get('moe_locality') or ''}\n\n"
                f"| الجزء 1 — القابلية الثابتة للفيضان | الجزء 2 — الجريان المحسوب |\n|---|---|\n"
                f"| الفئة **{p1.get('class_ar')}** (FHI = {p1.get('fhi')}) | {part2} |\n\n{s.get('shown_separately_ar', '')}")
        rows = [["الجزء 1", "FHI", p1.get("fhi")], ["الجزء 1", "فئة القابلية", p1.get("class_ar")]]
        if p2:
            rows += [["الجزء 2", "حالة الجريان", p2.get("status_ar")], ["الجزء 2", "المطر (مم)", p2.get("rain_mm")],
                     ["الجزء 2", "الفاقد الأولي قبل بدء الجريان (Ia) (مم)", p2.get("soil_holds_first_mm")],
                     ["الجزء 2", "الجريان (مم)", p2.get("runoff_mm")],
                     ["الجزء 2", "خلايا فيها جريان ضمن 250 م (%)", p2["within_250m"]["pct_cells_with_runoff"]],
                     ["الجزء 2", "خلايا فيها جريان ضمن 500 م (%)", p2["within_500m"]["pct_cells_with_runoff"]]]
        return text, {"title_ar": "بطاقة المدرسة", "columns": ["الجزء", "البند", "القيمة"], "rows": rows, "units": {}}
    if tool in ("schools_near", "schools_in_area"):
        g = s.get("group") or {}
        allr = g.get("all_results_summary") or {}
        lines = [s.get("message_ar") or ""]
        if allr.get("by_fhi_class"):
            lines.append("حسب فئة القابلية (كل المدارس الموجودة): " + _counts(allr["by_fhi_class"], CLASS_AR))
        if allr.get("by_runoff_status"):
            lines.append("حسب حالة الجريان: " + _counts(allr["by_runoff_status"], STATUS_AR))
        sort = s.get("sorting") or {}
        if sort.get("message_ar"):
            lines.append(f"↕️ {sort['message_ar']}")
        if g.get("truncated"):
            lines.append(f"الجدول يعرض {g.get('schools_shown')} من {g.get('schools_found')} مدرسة.")
        return "\n\n".join(x for x in lines if x), _school_table(s.get("schools") or [], tool == "schools_near")
    if tool == "aggregate":
        rows = []
        for gr in s.get("groups") or []:
            high = sum(v for k, v in (gr.get("by_fhi_class") or {}).items() if k in ("High", "Very high"))
            at_school = (gr.get("by_runoff_status") or {}).get("runoff_at_school", "—") if s.get("rain_source") else "—"
            rows.append([gr.get("label_ar") or gr.get("group"), gr.get("n_schools"), high, at_school])
        text = (f"📊 {s.get('scope_ar')}: {s.get('n_schools')} مدرسة في {s.get('n_groups')} مجموعة حسب "
                f"{s.get('group_by_ar')}.\n\n{s.get('note_ar') or ''}")
        return text, {"title_ar": f"المدارس حسب {s.get('group_by_ar')}",
                      "columns": ["المجموعة", "عدد المدارس", "منها في فئة مرتفعة أو مرتفعة جداً", "جريان محسوب عند المدرسة"],
                      "rows": rows, "units": {}}
    if tool == "area_by_class":
        rows = [[c["class_ar"], c["area_km2"], c["area_dunum"], c["pct_of_valid_area"]] for c in s.get("classes") or []]
        text = (f"🗺️ {s.get('area_label_ar')}: {s.get('area_km2')} كم² ({s.get('area_dunum')} دونم)، "
                f"بيانات FHI تغطي {s.get('fhi_coverage_pct')}٪.\n\n{s.get('message_ar')}")
        return text, {"title_ar": "مساحة فئات القابلية للفيضان", "columns": ["الفئة", "كم²", "دونم", "% من المساحة ذات البيانات"],
                      "rows": rows, "units": {"كم²": "km2 (whole 100 m cells)", "دونم": "dunum"}}
    if tool == "runoff_scenario":
        return s.get("message_ar") or "", None
    if tool == "pcbs_indicator":
        text = f"📊 {s.get('message_ar')}\n\nالمصدر: [{s.get('source_title')}]({s.get('source_url')})"
        return text, {"title_ar": "الجهاز المركزي للإحصاء الفلسطيني",
                      "columns": ["المؤشر", "المنطقة", "المستوى", "الفترة", "القيمة", "الوحدة", "نوع البيانات"],
                      "rows": [[s.get("label_ar"), s.get("geography_name_ar"), s.get("geography_level"), s.get("period"),
                                s.get("value"), s.get("unit"), s.get("data_type")]], "units": {}}
    if tool == "search_documents":
        ps = s.get("passages") or []
        if not ps:
            return s.get("message_ar") or "لا يوجد مقطع مناسب في الوثائق المفهرسة.", None
        body = re.sub(r"\s+", " ", re.sub(r"ـ{2,}", " ", ps[0]["passage"])).strip()
        body = re.sub(r"^.{0,40}?An\s*-\s*Najah Univ\. J\. Res\..{0,40}?\d{4}\s*", "", body)
        text = (f"📄 من الوثائق المفهرسة ({len(ps)} مقاطع):\n\n> {body[:600]}{'…' if len(body) > 600 else ''}\n\n"
                + "\n".join(f"- {p['cite']}" for p in ps))
        return text, None
    return s.get("message_ar") or "", None


def _limitations(r: dict, resp: dict) -> None:
    keys, texts = [], []
    blob = json.dumps(r.get("simple") or {}, ensure_ascii=False)
    if "no_modelled_runoff" in blob:
        keys.append("no_runoff_not_safe"), texts.append(NO_RUNOFF_NOT_SAFE)
    disc = (r.get("disclaimer") or {}).get("ar")
    if disc:
        keys.append("disclaimer"), texts.append(disc)
    for lim in r.get("limitations") or []:
        if lim["key"] not in keys:
            keys.append(lim["key"]), texts.append(lim["ar"])
    resp["limitations"] = texts
    resp["technical"]["limitation_keys"] = keys


def build(tool: str, r: dict, resp: dict, selection_layer: dict | None = None) -> dict:
    """Fill a contract response from one successful MCP result."""
    text, table = _text_and_table(tool, r)
    resp["text"] = "\n\n".join(x for x in (_rain_line(r), text) if x)
    resp["table"] = table
    resp["layers"] = ([selection_layer] if selection_layer else []) + _layers(r)
    resp["sources"] = [{"title": s.get("name"), "url": s.get("url") or "", "date": s.get("date") or ""}
                       for s in r.get("sources") or []]
    _limitations(r, resp)
    t = resp["technical"]
    t["crs"] = r.get("crs")
    t["forecast"] = _forecast_block(r)
    rs = (r.get("simple") or {}).get("rain_source") or {}
    t["scenario"] = {"rain_mode": "scenario", "scenario_mm": rs.get("rain_mm")} if rs.get("mode") == "scenario" else None
    t["warnings"] = r.get("warnings") or []
    t["mcp_technical"] = r.get("technical")
    t["units"] = r.get("units")
    return resp


def _selection_layer(selection: dict | None) -> dict | None:
    if not selection or selection.get("type") not in ("point", "polygon"):
        return None
    geom = ({"type": "Point", "coordinates": [selection["lon"], selection["lat"]]} if selection["type"] == "point"
            else selection["geometry"])
    return {"id": "selection", "title_ar": "التحديد على الخريطة", "kind": "study_area",
            "geojson": {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": geom, "properties": {}}]},
            "style": {"color": "#1d4ed8", "fill_color": "#1d4ed8", "weight": 2, "radius": 7}, "popup_fields": []}


# ------------------------------------------------------------------ errors -> status (interface contract §5 item 3)

KIND_AR = {"locality": "تجمع سكاني", "school": "مدرسة", "populated_place": "بلدة أو قرية", "governorate": "محافظة"}


def _cand_label(c: dict) -> str:
    kind = KIND_AR.get(c.get("kind"), c.get("kind_ar", ""))
    gov = c.get("governorate_ar") or ""
    return f"{c.get('name_ar') or c.get('name_en')} ({kind}{'، ' + gov if gov else ''})"


def _no_forecast_text(e: dict) -> str:
    d = e.get("details") or {}
    if d.get("requested_run_id"):
        return "لا يوجد تشغيل توقع بهذا المعرّف."
    if d.get("requested_date"):
        return f"لا يوجد توقع منشور ليوم {d['requested_date']}."
    latest = d.get("latest_available") or {}
    txt = "لا يوجد توقع منشور للغد بعد."
    if latest.get("forecast_day"):
        txt += f" آخر توقع متوفر هو ليوم {latest['forecast_day']} وهو **مؤرشف** (ليس توقع الغد)."
    return txt + " هذا لا يعني عدم وجود مطر أو فيضان."


def _no_forecast_options(details: dict) -> list:
    opts = ["سيناريو افتراضي 20 مم", "سيناريو افتراضي 50 مم"]
    latest = (details.get("latest_available") or {}).get("forecast_day")
    if latest:
        opts.append(f"آخر توقع مؤرشف ({latest})")
    return opts[:MAX_OPTIONS]


def _error(tool: str, r: dict, resp: dict, context: dict) -> dict:
    e = r["error"]
    code, details = e["code"], e.get("details") or {}
    resp["technical"]["error"] = {"tool": tool, "code": code, "details": details}
    if code == "ambiguous_place":
        cands = (e.get("candidates") or [])[:MAX_OPTIONS]
        context["candidates"] = {_cand_label(c): c["place_id"] for c in cands}
        resp.update(status="clarify", text=e.get("message_ar") or "أي مكان تقصد؟", options=list(context["candidates"]))
    elif code == "needs_radius":
        resp.update(status="clarify", text=e.get("message_ar"), options=list(RADIUS_OPTIONS))
    elif code == "too_large":
        resp.update(status="clarify", text=e.get("message_ar") or "المنطقة كبيرة جداً؛ اختر منطقة أصغر.")
    elif code == "invalid_input":
        resp.update(status="clarify", text=e.get("message_ar") or e.get("message_en"))
    elif code in ("data_unavailable", "internal_error"):
        resp.update(status="error", text=(e.get("message_ar") or "تعذّر تنفيذ الطلب.") + " (هذا ليس معناه عدم وجود فيضان.)")
    elif code == "incompatible_geography":
        names = {"country": "فلسطين", "region": "المنطقة (الضفة الغربية / قطاع غزة)", "governorate": "المحافظة",
                 "locality": "التجمع السكاني"}
        levels = "، ".join(names.get(x, x) for x in details.get("published_levels") or [])
        parent = (details.get("parent") or {}).get("name_ar")
        resp["text"] = (f"{e.get('message_ar')} ينشره على مستوى: **{levels}**."
                        + (f" يمكنك السؤال عن {parent}." if parent else "") + " لا نقسم القيم ولا ننقلها بين المستويات.")
        if parent:
            resp["options"] = [f"عدد المدارس في {parent}"]
    elif code == "no_forecast":
        resp.update(text=_no_forecast_text(e), options=_no_forecast_options(details))
    else:  # unknown_place, no_results, outside_coverage, no_data: status ok, said plainly
        resp["text"] = e.get("message_ar") or e.get("message_en")
    resp["text"] = resp["text"] or e.get("message_en") or code
    return resp


# ------------------------------------------------------------------ main entry

def answer(messages: list[dict], selection: dict | None = None, context: dict | None = None) -> dict:
    """Interface contract: answer(messages, selection, context) -> response dict (app/contract.py)."""
    context = dict(context or {})
    resp = empty_response()
    trace = resp["trace"]
    text = (messages[-1]["content"] if messages else "").strip()
    try:
        _route(text, selection, context, resp, trace)
    except Exception as exc:  # noqa: BLE001  (the interface must always get a valid response)
        resp = empty_response("تعذّر تنفيذ الطلب في المساعد التجريبي. هذا ليس معناه عدم وجود فيضان.", "error")
        resp["trace"] = trace + [{"tool": "test_assistant", "arguments": {}, "status": "internal_error",
                                  "result_summary": type(exc).__name__, "duration_ms": 0}]
    resp["text"] = (resp["text"] or "").strip() + "\n\n" + MOCK_NOTE
    resp["technical"]["agent"] = "test assistant (app/mock_agent.py), real MCP tools in-process"
    if resp["status"] != "clarify":
        context.pop("candidates", None)
    resp["context"] = context
    return resp


def _run(tool: str, args: dict, resp: dict, trace: list, context: dict, sel_layer=None) -> dict:
    """Call a tool; on no_forecast for a school tool, show the static part (rain_mode none) with the no-forecast note."""
    r = call(trace, tool, **args)
    context["last"] = {"tool": tool, "args": {k: v for k, v in args.items()
                                               if k not in ("rain_mode", "scenario_mm", "forecast_date", "run_id")}}
    context["last_tool"] = tool
    if r.get("ok"):
        if any(k in args for k in ("rain_mode", "scenario_mm", "forecast_date")):
            context["rain"] = {k: args[k] for k in ("rain_mode", "scenario_mm", "forecast_date") if args.get(k) is not None}
        context["rain_mode"] = (context.get("rain") or {}).get("rain_mode")
        context["scenario_mm"] = (context.get("rain") or {}).get("scenario_mm")
        run_id = ((r.get("technical") or {}).get("rain") or {}).get("run_id")
        if run_id:
            context["run_id"] = run_id
        return build(tool, r, resp, sel_layer)
    if r["error"]["code"] == "no_forecast" and tool in ("school_profile", "schools_near", "schools_in_area", "aggregate"):
        static_args = {k: v for k, v in args.items() if k not in ("scenario_mm", "forecast_date", "run_id")}
        static = call(trace, tool, **{**static_args, "rain_mode": "none"})
        if static.get("ok"):
            build(tool, static, resp, sel_layer)
            resp["text"] = _no_forecast_text(r["error"]) + "\n\nهذه **القابلية الثابتة فقط** (بدون مطر):\n\n" + resp["text"]
            resp["options"] = _no_forecast_options(r["error"].get("details") or {})
            resp["technical"]["error"] = {"tool": tool, "code": "no_forecast", "details": r["error"].get("details")}
            return resp
    _error(tool, r, resp, context)
    if sel_layer:
        resp["layers"] = [sel_layer]
    return resp


def _route(text: str, selection, context: dict, resp: dict, trace: list) -> None:
    q = parse(text)
    sel_layer = _selection_layer(selection)
    # 1. answers to a clarifying question
    cands = context.get("candidates") or {}
    if text in cands:
        q = {**parse(context.pop("pending_question", "")), "place_id": cands[text], "place_phrase": ""}
        for k in ("pcbs", "docs", "group_by"):
            q.pop(k, None)
    m = re.search(r"آخر توقع مؤرشف \((\d{4}-\d{2}-\d{2})\)", _digits(text))
    if m:
        q["forecast_date"] = m.group(1)

    # 2. a selection on the map goes with this question
    if selection and selection.get("type") == "school":
        context.update(school=selection["school_id"])
        _run("school_profile", {"school": selection["school_id"], **_rain(q, context, True)}, resp, trace, context)
        return
    if selection and selection.get("type") == "point":
        loc = {"lat": selection["lat"], "lon": selection["lon"]}
        context.update(location=loc, place_id=None, area=None)
        if q.get("radius_m"):
            context["radius_m"] = q["radius_m"]
            _run("schools_near", {"location": loc, "radius_m": q["radius_m"], "limit": 100, **_rain(q, context, True)},
                 resp, trace, context, sel_layer)
        elif q["wants_schools"]:
            context["last"] = {"tool": "schools_near", "args": {"location": loc, "limit": 100}}
            resp.update(status="clarify", text="ضمن أي مسافة من النقطة أبحث عن المدارس؟", options=list(RADIUS_OPTIONS))
            resp["layers"] = [sel_layer]
        else:
            _run("point_query", {"location": loc, **_rain(q, context, False)}, resp, trace, context, sel_layer)
        return
    if selection and selection.get("type") == "polygon":
        area = {"type": "polygon", "geojson": selection["geometry"], "crs": "EPSG:4326"}
        context.update(area=area, location=None, place_id=None)
        _area_question(area, q, context, resp, trace, sel_layer)
        return

    # 3. typed questions
    if q.get("school_id"):
        context.update(school=q["school_id"])
        _run("school_profile", {"school": q["school_id"], **_rain(q, context, True)}, resp, trace, context)
        return
    if q.get("pcbs"):
        geo = q.get("place_phrase") or ("نابلس" if q["pcbs"].startswith("schools") else None)
        if not geo:
            resp.update(status="clarify", text="عن أي تجمع سكاني تسأل؟", options=["سكان حوارة", "سكان بيتا"])
            return
        _run("pcbs_indicator", {"indicator": q["pcbs"], "geography": geo}, resp, trace, context)
        return
    if q.get("docs") and not q.get("place_id"):
        _run("search_documents", {"query": text[:500], "k": 3}, resp, trace, context)
        return
    if q.get("group_by"):
        area = context.get("area") if re.search(r"هنا|المنطقة", text) else None
        _run("aggregate", {"group_by": q["group_by"], "area": area, **_rain(q, context, True)}, resp, trace, context)
        return

    # 4. follow-ups on the previous answer: a distance, or another rain
    last = context.get("last")
    changes_rain = any(k in q for k in ("scenario_mm", "forecast_date", "rain_none", "forecast_tomorrow"))
    if last and not q.get("place_id") and (q.get("radius_m") or changes_rain) and len(q["place_phrase"]) < 2:
        tool, args = last["tool"], dict(last["args"])
        if q.get("radius_m"):
            context["radius_m"] = q["radius_m"]
            if tool == "schools_near":
                args["radius_m"] = q["radius_m"]
            elif isinstance(args.get("area"), dict) and args["area"].get("type") in ("place", "point", "name"):
                area = {**args["area"], "radius_m": q["radius_m"]}
                context["area"] = area
                if tool == "schools_in_area" and area["type"] == "place":
                    tool, args = "schools_near", {"location": {"place_id": area["place_id"]}, "radius_m": q["radius_m"],
                                                  "limit": 100}
                else:
                    args["area"] = area
        rain = {} if tool in NO_RAIN_TOOLS else _rain(q, context, tool not in ("point_query", "runoff_scenario"),
                                                      follow_up=True)
        sel = _selection_layer({"type": "point", **context["location"]}) if tool in ("point_query", "schools_near") and \
            context.get("location") else None
        _run(tool, {**args, **rain}, resp, trace, context, sel)
        return

    # 5. a place name
    place_id = q.get("place_id")
    if not place_id and len(q["place_phrase"]) >= 2:
        r = call(trace, "search_places", query=q["place_phrase"][:100], limit=6)
        if not r.get("ok"):
            _error("search_places", r, resp, context)
            if r["error"]["code"] == "unknown_place":
                resp.update(status="clarify", text=resp["text"] + " يمكنك أيضاً تحديد موقع على الخريطة أو السؤال عن "
                            "مدرسة برقمها.", options=["المدارس ضمن 500 م من بيتا", "سكان حوارة",
                                                       "ماذا يعني مؤشر خطر الفيضان؟", "NBL-1001"])
            return
        s = r["simple"]
        if s["resolution"] == "resolved" and s.get("results"):
            place_id = s["results"][0]["place_id"]
        elif s.get("results"):
            cands = s["results"][:MAX_OPTIONS]
            context["candidates"] = {_cand_label(c): c["place_id"] for c in cands}
            context["pending_question"] = text
            resp.update(status="clarify", text=s.get("message_ar") or "أي مكان تقصد؟", options=list(context["candidates"]))
            return
        else:
            resp.update(status="clarify", text=(s.get("message_ar") or "لم أجد هذا المكان.") +
                        " يمكنك أيضاً تحديد موقع على الخريطة أو السؤال عن مدرسة برقمها.",
                        options=["المدارس ضمن 500 م من بيتا", "سكان حوارة", "ماذا يعني مؤشر خطر الفيضان؟", "NBL-1001"])
            return
    if place_id:
        context.update(place_id=place_id, location=None)
        if place_id.startswith("sch:"):
            context.update(school=place_id)
            _run("school_profile", {"school": place_id, **_rain(q, context, True)}, resp, trace, context)
            return
        area = {"type": "place", "place_id": place_id}
        if q.get("radius_m"):
            area["radius_m"] = q["radius_m"]
            context["radius_m"] = q["radius_m"]
        context["area"] = area
        _area_question(area, q, context, resp, trace, None)
        return

    resp.update(status="clarify",
                text="حدّد موقعاً على الخريطة (نقطة أو مضلع)، أو اكتب اسم مكان مع مسافة، أو اسأل عن مدرسة برقمها (مثل NBL-1001).",
                options=["المدارس ضمن 500 م من بيتا", "سكان حوارة", "ماذا يعني مؤشر خطر الفيضان؟", "NBL-1001"])


def _area_question(area: dict, q: dict, context: dict, resp: dict, trace: list, sel_layer) -> None:
    if q.get("wants_classes"):
        _run("area_by_class", {"area": area, "include_geometry": True}, resp, trace, context, sel_layer)
    elif q.get("wants_runoff_area"):
        _run("runoff_scenario", {"area": area, **_rain(q, context, False)}, resp, trace, context, sel_layer)
    elif area.get("type") == "place" and "radius_m" in area:
        _run("schools_near", {"location": {"place_id": area["place_id"]}, "radius_m": area["radius_m"], "limit": 100,
                              **_rain(q, context, True)}, resp, trace, context, sel_layer)
    else:
        _run("schools_in_area", {"area": area, "limit": MAX_TABLE_ROWS, **_rain(q, context, True)}, resp, trace, context,
             sel_layer)
