"""Sayl website: home page, assistant page and a small JSON API over the same code as the Streamlit app.

Run:  python -m web.server            (http://127.0.0.1:8600; set SAYL_WEB_PORT / SAYL_WEB_HOST to change)

Routes
  /                 home page (web/static/index.html)
  /app              assistant page (web/static/app.html)
  /api/map          3D map data (web.data.map_data)
  /api/forecast     newest forecast run: rain in the map window + status of every school
  /api/status       which assistants are available
  /api/ask   POST   {messages, selection, context, assistant: "real" | "test"} -> interface response (app.contract)
  /static/...       scripts, styles, fonts, data

The answers come from the same functions as the Streamlit interface: assistant.agent.answer (the real
assistant, Qwen through Ollama) or app.mock_agent.answer (the test assistant: MCP tools without a language
model). Both are normalised and checked with app.contract, so the page always gets the same keys.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src import config  # noqa: E402,F401  (first: PROJ paths)

from starlette.applications import Starlette  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402
from starlette.requests import Request  # noqa: E402
from starlette.responses import FileResponse, JSONResponse  # noqa: E402
from starlette.routing import Mount, Route  # noqa: E402
from starlette.staticfiles import StaticFiles  # noqa: E402

from app import components as ui  # noqa: E402
from app import mock_agent  # noqa: E402
from app.contract import normalize_response, validate_response  # noqa: E402
from web import data as webdata  # noqa: E402

try:  # the real assistant, when it is installed (same import as app/streamlit_app.py)
    from assistant.agent import answer as real_answer  # type: ignore
except Exception:  # noqa: BLE001
    real_answer = None

log = logging.getLogger("sayl.web")
STATIC = Path(__file__).resolve().parent / "static"
MAX_MESSAGES = 20
MAX_CHARS = 2000


async def home(_: Request):
    return FileResponse(STATIC / "index.html")


async def app_page(_: Request):
    return FileResponse(STATIC / "app.html")


async def api_map(_: Request):
    return JSONResponse(await run_in_threadpool(webdata.map_data))


async def api_forecast(_: Request):
    try:
        return JSONResponse(await run_in_threadpool(webdata.forecast_data))
    except Exception as exc:  # noqa: BLE001 (the page shows a plain message; details go to the log)
        log.exception("forecast")
        return JSONResponse({"ok": False, "text_ar": "تعذّرت قراءة التوقع.", "text_en": "The forecast could not be read.",
                             "error": type(exc).__name__})


def _model_reachable() -> bool:
    """The full assistant needs the local language model server (Ollama); without it the page offers the test mode."""
    import urllib.request
    host = os.environ.get("SFR_LLM_HOST", "http://127.0.0.1:11434").rstrip("/")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(host + "/api/tags", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


async def api_status(_: Request):
    real = real_answer is not None and await run_in_threadpool(_model_reachable)
    return JSONResponse({"real": real, "test": True})


def _clean_messages(raw) -> list[dict]:
    out = []
    for m in (raw or [])[-MAX_MESSAGES:]:
        if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str):
            out.append({"role": m["role"], "content": m["content"][:MAX_CHARS]})
    return out


async def api_ask(request: Request):
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "invalid JSON"}, status_code=400)
    messages = _clean_messages(body.get("messages"))
    if not messages or messages[-1]["role"] != "user" or not messages[-1]["content"].strip():
        return JSONResponse({"error": "the last message must be a non-empty question"}, status_code=400)
    selection = body.get("selection") if isinstance(body.get("selection"), dict) else None
    context = body.get("context") if isinstance(body.get("context"), dict) else None
    use_real = body.get("assistant") == "real" and real_answer is not None
    fn = real_answer if use_real else mock_agent.answer
    try:
        raw = await run_in_threadpool(fn, messages, selection, context)
    except Exception as exc:  # noqa: BLE001 (same fallback as the Streamlit interface)
        log.exception("ask")
        raw = {"status": "error", "text": "تعذّر الاتصال بالمساعد.", "trace": [
            {"tool": "answer", "arguments": {}, "result_summary": f"{type(exc).__name__}", "status": "error"}]}
    r = normalize_response(raw)
    r["problems"] = validate_response(r)
    r["assistant"] = "real" if use_real else "test"
    r["display"] = display(r)
    return JSONResponse(r)


def display(r: dict) -> dict:
    """The same notes the Streamlit interface shows (app.components), so both interfaces say the same thing."""
    tech = r.get("technical") or {}
    must, rest = ui.split_limitations(r.get("limitations") or [], tech.get("limitation_keys"))
    return {"badge": ui.forecast_badge(tech), "scenario": bool(tech.get("scenario")), "notes": ui.warning_notes(tech),
            "must": must, "rest": rest, "steps": ui.school_selection_notes(tech) + ui.document_store_notes(tech)}


routes = [
    Route("/", home), Route("/app", app_page),
    Route("/api/map", api_map), Route("/api/forecast", api_forecast), Route("/api/status", api_status),
    Route("/api/ask", api_ask, methods=["POST"]),
    Mount("/static", StaticFiles(directory=STATIC), name="static"),
]
app = Starlette(routes=routes)


def main() -> None:
    import uvicorn
    logging.basicConfig(level=logging.INFO)
    host = os.environ.get("SAYL_WEB_HOST", "127.0.0.1")
    port = int(os.environ.get("SAYL_WEB_PORT", "8600"))
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
