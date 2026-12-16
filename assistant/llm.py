"""The language model behind one small interface, so the agent does not depend on a provider.

`ChatModel.chat(messages, tools)` is all the agent uses. Messages are plain dicts:
    {"role": "system" | "user" | "assistant" | "tool", "content": str,
     "tool_calls": [ToolCall, ...]  (assistant only), "tool_name": str  (tool only)}
Only the local Ollama adapter exists. A cloud provider is deliberately not implemented (it needs the approval
of the team and the professor); adding one means one class here and one line in PROVIDERS.

Ollama's native /api/chat is used, not its OpenAI-compatible endpoint: only the native one accepts `num_ctx`,
and the default context (4,096 tokens on a 4 GB GPU) is smaller than our tool list.
"""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from assistant.settings import Settings


class ModelError(RuntimeError):
    """The model answered with an error."""


class ModelUnavailable(ModelError):
    """The local server is not running, or the model is not installed."""


class ModelTimeout(ModelError):
    """No answer within the time limit."""


@dataclass
class ToolCall:
    name: str
    arguments: Any


@dataclass
class ModelReply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    thinking: str = ""
    stats: dict = field(default_factory=dict)


class ChatModel(Protocol):
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ModelReply: ...
    def structured(self, messages: list[dict], schema: dict) -> str: ...
    def describe(self) -> dict: ...


class OllamaModel:
    """Native tool calling through a local Ollama server."""

    def __init__(self, settings: Settings):
        self.s = settings.check()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # never through a proxy
        self._info: dict | None = None
        self.num_gpu = self.s.num_gpu

    # ---- HTTP
    def _post(self, path: str, body: dict, timeout: float) -> dict:
        req = urllib.request.Request(self.s.host.rstrip("/") + path, json.dumps(body).encode("utf-8"),
                                     {"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            if exc.code == 404:
                raise ModelUnavailable(f"model {self.s.model!r} is not installed (ollama pull {self.s.model})") from None
            raise ModelError(f"Ollama error {exc.code}: {detail}") from None
        except (TimeoutError, socket.timeout):
            raise ModelTimeout(f"no answer from {self.s.model} within {timeout:g} s") from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                raise ModelTimeout(f"no answer from {self.s.model} within {timeout:g} s") from None
            raise ModelUnavailable(f"the Ollama server does not answer at {self.s.host}: {exc.reason}") from None
        except (ConnectionError, json.JSONDecodeError) as exc:
            raise ModelError(f"the connection to Ollama broke: {exc}") from None

    def describe(self) -> dict:
        if self._info is None:
            r = self._post("/api/show", {"model": self.s.model}, 30)
            self._info = {"provider": "ollama", "model": self.s.model, "capabilities": r.get("capabilities", []),
                          **{k: r.get("details", {}).get(k) for k in ("family", "parameter_size", "quantization_level")}}
            if "tools" not in self._info["capabilities"]:
                raise ModelUnavailable(f"model {self.s.model!r} has no tool calling")
        return self._info

    # ---- chat
    @staticmethod
    def _wire(m: dict) -> dict:
        out = {"role": m["role"], "content": m.get("content") or ""}
        if m.get("tool_calls"):
            out["tool_calls"] = [{"function": {"name": c.name, "arguments": c.arguments}} for c in m["tool_calls"]]
        if m.get("tool_name"):
            out["tool_name"] = m["tool_name"]
        return out

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> ModelReply:
        info = self.describe()
        options = {"num_ctx": self.s.num_ctx, "num_predict": self.s.num_predict, "temperature": self.s.temperature,
                   "seed": 1}
        if self.num_gpu is not None:
            options["num_gpu"] = self.num_gpu
        body = {"model": self.s.model, "stream": False, "messages": [self._wire(m) for m in messages],
                "options": options, "keep_alive": self.s.keep_alive}
        if tools:
            body["tools"] = tools
        if "thinking" in info["capabilities"]:
            body["think"] = self.s.think
        t0 = time.perf_counter()
        try:
            r = self._post("/api/chat", body, self.s.model_timeout_s)
        except (ModelTimeout, ModelUnavailable):
            raise
        except ModelError as exc:
            if self.num_gpu is not None and _is_memory_error(str(exc)):
                self.num_gpu = None                              # another program uses the GPU: let Ollama split the model
                options.pop("num_gpu")
            elif "pars" not in str(exc).lower():                 # a malformed tool call is worth one more try
                raise
            r = self._post("/api/chat", body, self.s.model_timeout_s)
        msg = r.get("message") or {}
        calls = []
        for c in msg.get("tool_calls") or []:
            fn = c.get("function") or {}
            calls.append(ToolCall(str(fn.get("name") or ""), fn.get("arguments")))
        ns = 1e9
        stats = {"seconds": round(time.perf_counter() - t0, 2), "load_s": round(r.get("load_duration", 0) / ns, 2),
                 "prompt_tokens": r.get("prompt_eval_count"), "prompt_s": round(r.get("prompt_eval_duration", 0) / ns, 2),
                 "output_tokens": r.get("eval_count"), "output_s": round(r.get("eval_duration", 0) / ns, 2),
                 "done_reason": r.get("done_reason")}
        return ModelReply((msg.get("content") or "").strip(), calls, msg.get("thinking") or "", stats)


    def structured(self, messages: list[dict], schema: dict) -> str:
        """JSON text that follows a schema (used by the claim check). No tools, no thinking."""
        options = {"num_ctx": self.s.num_ctx, "num_predict": 900, "temperature": 0.0, "seed": 1}
        if self.num_gpu is not None:
            options["num_gpu"] = self.num_gpu
        body = {"model": self.s.model, "stream": False, "messages": [self._wire(m) for m in messages], "format": schema,
                "options": options, "keep_alive": self.s.keep_alive}
        if "thinking" in self.describe()["capabilities"]:
            body["think"] = False
        return (self._post("/api/chat", body, self.s.model_timeout_s).get("message") or {}).get("content") or ""


def _is_memory_error(text: str) -> bool:
    return any(w in text.lower() for w in ("memory", "alloc", "unable to load", "failed to load", "terminated", "exit status"))


PROVIDERS = {"ollama": OllamaModel}


def create(settings: Settings) -> ChatModel:
    if settings.provider not in PROVIDERS:
        raise ModelUnavailable(f"provider {settings.provider!r} is not available; installed: {sorted(PROVIDERS)}. "
                               "Cloud providers are not enabled in this project.")
    return PROVIDERS[settings.provider](settings)
