"""Assistant <-> interface contract (H9), final version.

Basmala's proposal of 14 Dec (`a524aaf`) with Zaina's additions of 15 Dec (`docs/PRE_AGENT_STABILIZATION.md`
§5), accepted by Basmala on 16 Dec. Full text: docs/INTERFACE_CONTRACT.md.

The interface calls ONE function of the assistant:

    answer(messages, selection=None, context=None) -> dict

- messages   [{"role": "user" | "assistant", "content": str}, ...], oldest first; the last one is the new question.
- selection  what the user picked on the map for THIS question, or None:
               {"type": "point", "lon": float, "lat": float}
               {"type": "polygon", "geometry": <GeoJSON Polygon, EPSG:4326>}
               {"type": "school", "school_id": "NBL-1001"}
- context    the "context" of the previous response, passed back unchanged (None on the first question). The
             assistant keeps no other state between calls.

The interface never selects forecast files itself: everything about the rain comes from the response
(`technical.forecast` / `technical.scenario`), which the assistant copies from the MCP tools.
"""
from __future__ import annotations

STATUSES = ("ok", "clarify", "error")
LAYER_KINDS = ("study_area", "schools", "points", "polygons", "lines")
MAX_OPTIONS = 4             # one clarifying question per turn, at most 4 suggested replies
MAX_TABLE_ROWS = 323        # one row per school at most; larger results are summarised with counts
SCENARIO_LABEL = "سيناريو افتراضي — ليس توقعاً"
NO_RUNOFF_SENTENCE = "عدم وجود جريان في النموذج ليس ضماناً للسلامة"
MANDATORY_LIMITATIONS = ("no_runoff_not_safe", "static_vs_forecast", "archived_forecast", "provider_run_unverified")
FORECAST_KEYS = ("rain_mode", "run_id", "forecast_day", "targets_tomorrow", "freshness_status", "model_run_utc",
                 "published_utc", "model_age_hours", "provider", "last_successful_refresh", "refresh_status",
                 "provenance_schema")

RESPONSE_KEYS = {
    "status": "one of STATUSES. MCP ok / unknown_place / no_results / outside_coverage / no_data / no_forecast / "
              "incompatible_geography -> ok; ambiguous_place / needs_radius / too_large / user-fixable invalid_input "
              "-> clarify; data_unavailable / internal_error -> error",
    "text": "answer in Arabic (Markdown allowed); for 'clarify', the one question",
    "options": f"suggested short replies shown as buttons (at most {MAX_OPTIONS}); may be empty",
    "layers": "map layers: {id, title_ar, kind (LAYER_KINDS), geojson (FeatureCollection, EPSG:4326), "
              "style {color, fill_color, radius, weight}, popup_fields}; the selected point / polygon is returned as a "
              "study_area layer; the FHI raster stays an interface overlay",
    "table": f"None or {{title_ar, columns, rows (at most {MAX_TABLE_ROWS}), units}}",
    "sources": "[{title, url, date}] of every dataset or document used",
    "limitations": "Arabic sentences for display (mandatory ones: see MANDATORY_LIMITATIONS)",
    "technical": "dict: crs, forecast (FORECAST_KEYS, when forecast rain was used) or scenario {rain_mode, "
                 "scenario_mm}, limitation_keys (parallel to limitations), warnings (MCP codes), ...",
    "trace": "one entry per MCP call: {tool, arguments, status (ok or error code), result_summary, duration_ms}",
    "context": "passed back on the next call: place_id, area, radius_m, rain_mode, run_id, scenario_mm, last_tool",
}


def empty_response(text: str = "", status: str = "ok") -> dict:
    return {"status": status, "text": text, "options": [], "layers": [], "table": None, "sources": [],
            "limitations": [], "technical": {}, "trace": [], "context": {}}


def validate_response(r: dict) -> list[str]:
    """Problems with a response (empty list = valid). The interface shows them in Technical Details."""
    problems = []
    if not isinstance(r, dict):
        return ["response is not a dict"]
    for k in RESPONSE_KEYS:
        if k not in r:
            problems.append(f"missing key '{k}'")
    if r.get("status") not in STATUSES:
        problems.append(f"status must be one of {STATUSES}")
    if not isinstance(r.get("text", ""), str) or (r.get("status") in ("ok", "clarify") and not r.get("text")):
        problems.append("text must be a non-empty string")
    for k in ("options", "sources", "limitations", "trace", "layers"):
        if k in r and not isinstance(r[k], list):
            problems.append(f"{k} must be a list")
    for k in ("technical", "context"):
        if k in r and not isinstance(r[k], dict):
            problems.append(f"{k} must be a dict")
    if problems:
        return problems
    if len(r["options"]) > MAX_OPTIONS:
        problems.append(f"at most {MAX_OPTIONS} options")
    for i, layer in enumerate(r["layers"]):
        if layer.get("kind") not in LAYER_KINDS:
            problems.append(f"layer {i}: kind must be one of {LAYER_KINDS}")
        gj = layer.get("geojson") or {}
        if gj.get("type") != "FeatureCollection" or not isinstance(gj.get("features"), list):
            problems.append(f"layer {i}: geojson must be a FeatureCollection")
        for f in gj.get("features", [])[:50]:
            xy = _first_xy(f.get("geometry") or {})
            if xy and not (-180 <= xy[0] <= 180 and -90 <= xy[1] <= 90):
                problems.append(f"layer {i}: coordinates are not lon/lat (EPSG:4326)")
                break
    t = r["table"]
    if t is not None:
        if not isinstance(t.get("columns"), list) or not isinstance(t.get("rows"), list):
            problems.append("table needs columns and rows lists")
        else:
            if any(len(row) != len(t["columns"]) for row in t["rows"]):
                problems.append("table rows must have one value per column")
            if len(t["rows"]) > MAX_TABLE_ROWS:
                problems.append(f"table has more than {MAX_TABLE_ROWS} rows")
    for i, step in enumerate(r["trace"]):
        if not isinstance(step, dict) or not step.get("tool") or "status" not in step:
            problems.append(f"trace {i}: needs tool and status")
    tech = r["technical"]
    keys = tech.get("limitation_keys")
    if keys is not None and len(keys) != len(r["limitations"]):
        problems.append("technical.limitation_keys must be parallel to limitations")
    fc = tech.get("forecast")
    if fc:
        missing = [k for k in ("run_id", "forecast_day", "freshness_status", "model_run_utc") if k not in fc]
        if missing:
            problems.append(f"technical.forecast is missing {missing}")
        if fc.get("freshness_status") == "past" and "archived_forecast" not in (keys or []):   # today / later are not archived
            problems.append("an archived forecast needs the archived_forecast limitation")
    if tech.get("scenario") and SCENARIO_LABEL not in r["text"]:
        problems.append(f"a scenario answer must say '{SCENARIO_LABEL}'")
    if _mentions_no_runoff(r) and not any("ضمان" in x for x in r["limitations"]):
        problems.append("no_modelled_runoff needs the 'not a guarantee of safety' sentence")
    return problems


def _mentions_no_runoff(r: dict) -> bool:
    t = r.get("table") or {}
    cells = [str(c) for row in t.get("rows") or [] for c in row]
    props = [str(v) for layer in r.get("layers") or [] for f in (layer.get("geojson") or {}).get("features", [])
             for v in (f.get("properties") or {}).values()]
    return any("no_modelled_runoff" in x or "لا جريان محسوب" in x for x in cells + props) or "لا جريان محسوب" in r.get("text", "")


def _first_xy(geom: dict):
    c = geom.get("coordinates")
    while isinstance(c, list) and c and isinstance(c[0], list):
        c = c[0]
    return c if isinstance(c, list) and len(c) >= 2 and all(isinstance(v, (int, float)) for v in c[:2]) else None


# Plan 9.1 names the keys answer_text / map_layers / tool_trace; both spellings are accepted.
ALIASES = {"answer_text": "text", "map_layers": "layers", "tool_trace": "trace"}


def normalize_response(r) -> dict:
    """Accept either key spelling and fill missing keys with empty values, so the interface never crashes."""
    if not isinstance(r, dict):
        out = empty_response("لم يرجع المساعد إجابة صالحة.", "error")
        out["technical"] = {"raw": repr(r)[:500]}
        return out
    out = empty_response()
    for k, v in r.items():
        out[ALIASES.get(k, k)] = v
    if out["status"] not in STATUSES:
        out["status"] = "ok"
    for k in ("options", "layers", "sources", "limitations", "trace"):
        if not isinstance(out[k], list):
            out[k] = []
    for k in ("technical", "context"):
        if not isinstance(out[k], dict):
            out[k] = {}
    return out
