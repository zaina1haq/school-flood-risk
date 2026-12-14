"""Assistant <-> UI interface contract (H9). Proposal by Basmala, 14 Dec 2026, to confirm with Zaina.

The UI calls ONE function of the assistant:

    answer(messages, selection=None, context=None) -> dict

- messages   list of {"role": "user" | "assistant", "content": str}, oldest first; the last one is the new question.
- selection  what the user picked on the map, or None:
               {"type": "point", "lon": float, "lat": float}
               {"type": "polygon", "geometry": <GeoJSON Polygon, EPSG:4326>}
               {"type": "school", "school_id": "NBL-1001"}
- context    the "context" dict of the previous response, passed back unchanged (the assistant keeps the study
             area, distance and run there, so follow-ups such as "change to 800 m" work). None on the first call.

The response is a JSON-serialisable dict (RESPONSE_KEYS). Everything for the map is GeoJSON in EPSG:4326
(what Leaflet draws); every distance and area is computed in EPSG:28191 and says so in "technical".
The UI shows a Simple View (text, map, table, sources) and a Technical Details view (technical, limitations,
trace, raw JSON).
"""
from __future__ import annotations

STATUSES = ("ok", "clarify", "error")
LAYER_KINDS = ("study_area", "schools", "points", "polygons", "lines")
RESPONSE_KEYS = {
    "status": "one of STATUSES; 'clarify' = the assistant asks one question before answering",
    "text": "answer in Arabic (Markdown allowed); for 'clarify', the question",
    "options": "list of short suggested replies (buttons) for 'clarify'; may be empty",
    "layers": "list of map layers: {id, title_ar, kind (LAYER_KINDS), geojson (FeatureCollection, EPSG:4326), "
              "style {color, fill_color, radius, weight}, popup_fields [property names]}",
    "table": "None or {title_ar, columns [str], rows [[...]], units {column: unit}}",
    "sources": "list of {title, url, date}: every dataset or document the answer used",
    "limitations": "list of short Arabic sentences the answer must carry (e.g. 'not a guarantee of safety')",
    "technical": "dict: crs, units, run, window_local_date, distance_method, ... (Technical Details view)",
    "trace": "list of {tool, arguments, result_summary, status, duration_ms}: the tool calls, in order",
    "context": "dict passed back on the next call (study area, radius, run, last place)",
}


def empty_response(text: str = "", status: str = "ok") -> dict:
    return {"status": status, "text": text, "options": [], "layers": [], "table": None, "sources": [],
            "limitations": [], "technical": {}, "trace": [], "context": {}}


def validate_response(r: dict) -> list[str]:
    """Problems with a response (empty list = valid). The UI shows them in Technical Details instead of crashing."""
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
    for i, layer in enumerate(r.get("layers") or []):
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
    t = r.get("table")
    if t is not None:
        if not isinstance(t.get("columns"), list) or not isinstance(t.get("rows"), list):
            problems.append("table needs columns and rows lists")
        elif any(len(row) != len(t["columns"]) for row in t["rows"]):
            problems.append("table rows must have one value per column")
    for k in ("options", "sources", "limitations", "trace"):
        if k in r and not isinstance(r[k], list):
            problems.append(f"{k} must be a list")
    if "context" in r and not isinstance(r["context"], dict):
        problems.append("context must be a dict")
    return problems


def _first_xy(geom: dict):
    c = geom.get("coordinates")
    while isinstance(c, list) and c and isinstance(c[0], list):
        c = c[0]
    return c if isinstance(c, list) and len(c) >= 2 and all(isinstance(v, (int, float)) for v in c[:2]) else None


# Plan 9.1 names the keys answer_text / map_layers / tool_trace; both spellings are accepted.
ALIASES = {"answer_text": "text", "map_layers": "layers", "tool_trace": "trace"}


def normalize_response(r) -> dict:
    """Accept either key spelling and fill missing keys with empty values, so the UI never crashes."""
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
