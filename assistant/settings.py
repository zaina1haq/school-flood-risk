"""Settings of the assistant. Every value can be changed by an environment variable, never in code.

Local inference only (course requirement, 16 Dec): the endpoint must be this computer and the model must not
be an Ollama cloud model. Another provider would be a new adapter in `assistant/llm.py`, not a setting here.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from urllib.parse import urlparse

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


class SettingsError(ValueError):
    pass


@dataclass(frozen=True)
class Settings:
    provider: str = "ollama"
    model: str = "qwen3.5:4b"
    host: str = "http://127.0.0.1:11434"
    num_ctx: int = 12288            # the 13 tool schemas and the instructions need about 7,000 tokens
    num_predict: int = 500          # longest model output of one round
    temperature: float = 0.0
    think: bool = False             # models with a thinking mode: off by default (measured, MODEL_EVALUATION.md)
    keep_alive: str = "30m"         # keeps the model and its cached tool list in memory between questions
    num_gpu: int | None = 99        # 99 = all layers on the GPU (measured: 35 instead of 8 tokens/s); None = Ollama decides.
    #                                 If the GPU memory is not enough, the adapter falls back to None by itself.
    model_timeout_s: float = 300.0
    tool_timeout_s: float = 60.0
    max_rounds: int = 6             # model rounds in one answer
    max_tool_calls: int = 8
    max_rejections: int = 3         # invalid calls sent back to the model before giving up

    def check(self) -> "Settings":
        u = urlparse(self.host)
        if u.scheme != "http" or u.hostname not in LOCAL_HOSTS:
            raise SettingsError(f"SFR_LLM_HOST must be this computer (127.0.0.1), not {self.host!r}.")
        if self.model.split(":")[-1].endswith("cloud"):
            raise SettingsError(f"{self.model!r} is an Ollama cloud model; only local models are allowed.")
        return self


_ENV = {"provider": "SFR_LLM_PROVIDER", "model": "SFR_LLM_MODEL", "host": "SFR_LLM_HOST", "num_ctx": "SFR_LLM_NUM_CTX",
        "num_predict": "SFR_LLM_NUM_PREDICT", "temperature": "SFR_LLM_TEMPERATURE", "think": "SFR_LLM_THINK",
        "keep_alive": "SFR_LLM_KEEP_ALIVE", "num_gpu": "SFR_LLM_NUM_GPU", "model_timeout_s": "SFR_LLM_TIMEOUT_S"}


def load(environ=None, **overrides) -> Settings:
    env = os.environ if environ is None else environ
    base, values = Settings(), {}
    for field, var in _ENV.items():
        raw = (env.get(var) or "").strip()
        if not raw:
            continue
        default = getattr(base, field)
        try:
            if isinstance(default, bool):
                values[field] = raw.lower() in ("1", "true", "yes", "on")
            elif field == "num_gpu" and raw.lower() == "auto":
                values[field] = None
            elif field == "num_gpu" or isinstance(default, int):
                values[field] = int(raw)
            elif isinstance(default, float):
                values[field] = float(raw)
            else:
                values[field] = raw
        except ValueError:
            raise SettingsError(f"{var}={raw!r} is not a valid value.") from None
    return replace(base, **{**values, **overrides}).check()
