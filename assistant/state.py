"""Conversation state. It travels in the interface `context` dict; the agent keeps nothing else between questions."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from src import config

VERSION = 1
MAX_PLACES = 40
MAX_LISTED = 30
SELECTION = "MAP_SELECTION"          # the word the model writes for "what the user picked on the map"


def local_now() -> datetime:
    return datetime.now(ZoneInfo(config.RAIN_TIMEZONE))


def new_context() -> dict:
    return {"v": VERSION, "local_day": None, "place_id": None, "place_label": None, "area": None, "radius_m": None,
            "rain_mode": None, "run_id": None, "run_day": None, "forecast_date": None, "scenario_mm": None,
            "last_tool": None, "last_args": None, "last_search": None, "places": {}, "selection": None, "pending": None, "listed": None}


def load_context(raw, today) -> dict:
    """The context of the previous answer, cleaned. A run of an earlier local day is never carried over."""
    ctx = new_context()
    if isinstance(raw, dict) and raw.get("v") == VERSION:
        for k in ctx:
            if k in raw:
                ctx[k] = raw[k]
    if not isinstance(ctx["places"], dict):
        ctx["places"] = {}
    if ctx["local_day"] != today.isoformat():
        ctx["run_id"] = ctx["run_day"] = None                 # the day changed: "tomorrow" is another day now
        ctx["local_day"] = today.isoformat()
    return ctx


def remember_places(ctx: dict, items: list[tuple[str, str]]) -> None:
    for pid, label in items:
        if pid:
            ctx["places"].pop(pid, None)
            ctx["places"][pid] = label or pid
    while len(ctx["places"]) > MAX_PLACES:
        ctx["places"].pop(next(iter(ctx["places"])))


def remember_list(ctx: dict, items: list[tuple[str, str]]) -> None:
    """The last list the user saw, in the order of the table: "the second one" is resolved from it, never by the model."""
    items = [(i, n) for i, n in items if i]
    ctx["listed"] = {"n": len(items), "items": [list(x) for x in items[:MAX_LISTED]], "end": [list(x) for x in items[-2:]]} if items else None


def listed_item(ctx: dict, position: int) -> tuple[str, str] | None:
    """Item number `position` (1 = first, -1 = last, -2 = the one before it) of the last list, or None."""
    x = ctx.get("listed")
    if not isinstance(x, dict) or not isinstance(x.get("items"), list) or not isinstance(x.get("n"), int):
        return None
    n = x["n"]
    k = position if position > 0 else n + 1 + position
    if not 1 <= k <= n:
        return None
    rows = x["items"] if k <= len(x["items"]) else x.get("end") or []
    i = k - 1 if k <= len(x["items"]) else len(rows) - 1 - (n - k)
    return tuple(rows[i]) if 0 <= i < len(rows) else None


def selection_text(sel) -> str:
    if not isinstance(sel, dict):
        return "none"
    if sel.get("type") == "school":
        return f"school {sel.get('school_id')}"
    if sel.get("type") == "point":
        return (f'the user selected ONE POINT; "here", "هون", "هنا", "هذه النقطة" mean it. Location: {{"name": "{SELECTION}"}}; '
                f'area: {{"type": "name", "name": "{SELECTION}", "radius_m": <distance given by the user>}}')
    if sel.get("type") == "polygon":
        return (f'the user drew ONE AREA; "here", "هون", "هذه المنطقة" mean it. Area: {{"type": "name", "name": "{SELECTION}"}} '
                '(use schools_in_area, area_by_class, runoff_scenario or aggregate)')
    return "none"


def visible_args(args: dict | None) -> dict:
    """Arguments of a previous call as the model sees them: coordinates of a selection stay out, None is dropped."""
    out = {}
    for k, v in (args or {}).items():
        if v is None or k == "run_id":
            continue
        if isinstance(v, dict) and (v.get("type") == "polygon" or v.get("_selection")):
            v = {"type": "name", "name": SELECTION} if "type" in v else {"name": SELECTION}
        out[k] = v
    return out


def state_block(ctx: dict, selection, now: datetime) -> str:
    today = now.date()
    lines = [f"today = {today} ({today:%A}), tomorrow = {today + timedelta(days=1)} (Asia/Hebron)",
             f"map selection: {selection_text(selection)}"]
    if ctx["last_tool"]:
        lines.append(f"previous call: {ctx['last_tool']} {json.dumps(visible_args(ctx['last_args']), ensure_ascii=False)}")
        if ctx["place_label"]:
            lines.append(f"previous place: {ctx['place_label']}" + (f" ({ctx['place_id']})" if ctx["place_id"] else ""))
    if ctx["last_search"]:
        lines.append(f"previous document search: {ctx['last_search']} (its passages are gone; a new question about documents "
                     "needs a new search_documents call)")
    if isinstance(ctx.get("listed"), dict) and ctx["listed"].get("items"):
        shown = ctx["listed"]
        lines.append(f"last list shown to the user ({shown['n']} items), in this order: " + "; ".join(
            f"{i}. {k} = {v}" for i, (k, v) in enumerate(shown["items"][:8], 1)) + (f"; ... last: {shown['end'][-1][0]} = {shown['end'][-1][1]}" if shown["n"] > 8 else ""))
    schools = [f"{k} = {v}" for k, v in list(ctx["places"].items())[-8:]]
    if schools:
        lines.append("known places and schools: " + "; ".join(schools))
    return "\n".join(lines)
