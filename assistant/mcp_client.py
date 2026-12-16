"""One long-lived MCP session (real stdio subprocess), usable from ordinary synchronous code.

The server is started once and kept: starting it takes about 5 s. It runs in its own event loop in a
background thread, because the interface (Streamlit) is synchronous. The environment is the documented client
contract `src.model_cache.client_env()`.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import sys
import threading
import time
from dataclasses import dataclass

from src import config
from src.model_cache import client_env

START_TIMEOUT_S = 60.0


class McpUnavailable(RuntimeError):
    """The MCP server could not be started, or it stopped."""


@dataclass
class ToolResult:
    """`payload` = the structured result ({"ok": true|false, ...}); `protocol_error` = the call itself failed."""
    payload: dict | None
    protocol_error: str | None = None
    ms: int = 0

    @property
    def ok(self) -> bool:
        return self.protocol_error is None and bool(self.payload and self.payload.get("ok"))


class McpTools:
    def __init__(self, timeout_s: float = 60.0):
        self.timeout_s = timeout_s
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._loop = self._client = self._stop = None
        self._tools: list | None = None

    # ---- life cycle
    def _run(self, ready: concurrent.futures.Future) -> None:
        async def session():
            from mcp import Client, StdioServerParameters
            params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"],
                                           cwd=str(config.ROOT), env=client_env())
            async with Client(params) as client:
                tools = (await client.list_tools()).tools
                self._stop = asyncio.Event()
                ready.set_result((asyncio.get_running_loop(), client, tools))
                await self._stop.wait()
        try:
            asyncio.run(session())
        except BaseException as exc:  # noqa: BLE001 (reported to the caller that waits)
            if not ready.done():
                ready.set_exception(McpUnavailable(f"the MCP server did not start: {type(exc).__name__}: {exc}"))
        finally:
            self._client = None

    def start(self) -> None:
        with self._lock:
            if self._client is not None and self._thread and self._thread.is_alive():
                return
            ready: concurrent.futures.Future = concurrent.futures.Future()
            self._thread = threading.Thread(target=self._run, args=(ready,), name="mcp-session", daemon=True)
            self._thread.start()
            try:
                self._loop, self._client, self._tools = ready.result(START_TIMEOUT_S)
            except concurrent.futures.TimeoutError:
                raise McpUnavailable(f"the MCP server did not start within {START_TIMEOUT_S:g} s") from None

    def close(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive() and self._stop is not None:
                try:
                    self._loop.call_soon_threadsafe(self._stop.set)
                except RuntimeError:
                    pass
                self._thread.join(10)
            self._client = None

    # ---- use
    def list_tools(self) -> list:
        self.start()
        return list(self._tools or [])

    def call(self, name: str, arguments: dict) -> ToolResult:
        """Call a tool. A timeout or a lost server is a protocol error; the server is restarted once if it died."""
        t0 = time.perf_counter()
        error = "unknown"
        for attempt in (1, 2):
            self.start()
            fut = asyncio.run_coroutine_threadsafe(self._client.call_tool(name, arguments), self._loop)
            try:
                r = fut.result(self.timeout_s)
            except concurrent.futures.TimeoutError:
                fut.cancel()
                return ToolResult(None, f"timeout after {self.timeout_s:g} s", int((time.perf_counter() - t0) * 1000))
            except Exception as exc:  # noqa: BLE001 (any transport failure)
                error = f"{type(exc).__name__}: {exc}"[:300]
                if attempt == 1 and not (self._thread and self._thread.is_alive() and self._client is not None):
                    continue                                     # the server died: one restart
                if attempt == 1:
                    self.close()                                 # broken session: one clean restart
                    continue
                break
            ms = int((time.perf_counter() - t0) * 1000)
            if r.is_error or not isinstance(r.structured_content, dict):
                text = " ".join(getattr(c, "text", "") or "" for c in (r.content or []))[:400]
                return ToolResult(None, text or "the tool returned no structured result", ms)
            return ToolResult(r.structured_content, None, ms)
        return ToolResult(None, error, int((time.perf_counter() - t0) * 1000))
