"""Where the document-search embedding model lives on this machine (audit finding AUD2-F01, 15 Dec).

Why this module exists
----------------------
fastembed keeps its model in a cache folder. Without an explicit folder it uses
`FASTEMBED_CACHE_PATH` if that variable is set, otherwise the SYSTEM TEMP folder (which is cleaned
and differs per process). The MCP stdio client starts the server with a reduced environment
(`mcp.client.stdio.get_default_environment()`), so a variable set only in the parent terminal is
NOT inherited: the server then looked in the temp folder, found nothing and could not search
(audit: 511/512 tests with the variable set only in the parent, 503/512 with no cache at all).

The rule (one place, used by the server, the tests and the provisioning script)
-------------------------------------------------------------------------------
The cache folder is resolved explicitly, in this order:
1. `SFR_MODEL_CACHE`        project variable (forward it through an MCP client's `env` block);
2. `FASTEMBED_CACHE_PATH`   fastembed's own variable (kept for compatibility);
3. the platform user cache folder `platformdirs.user_cache_dir("fastembed_cache", appauthor=False,
   opinion=False)`: on Windows `%LOCALAPPDATA%\\fastembed_cache`, on Linux `~/.cache/fastembed_cache`,
   on macOS `~/Library/Caches/fastembed_cache`. It is resolved through the operating system, not from
   a user name or an environment variable, so a subprocess with a reduced environment finds it too.

MCP client contract (AUD2-F01 follow-up, 15 Dec): a client that starts the server over stdio MUST
forward the folder IT resolved, as `SFR_MODEL_CACHE`, in the `env` block (`client_env()` builds
that block). The platform default (3.) is only a fallback: a subprocess may resolve it differently
from its parent (another user, a sandbox, a service account), so tests and the agent never rely on
it. A model at the platform default is a separate deployment check, not a requirement.

The folder is passed to fastembed as `cache_dir`, and the server loads the model with
`local_files_only=True`: it never downloads during a user request, so a search works offline once
the model is provisioned (`python scripts/provision_rag_model.py`, needs internet once).
"""
from __future__ import annotations

import os
from pathlib import Path

# Settings of the vector store that the server process must see (mcp_server/vector_store.py). PGPASSWORD is left out on
# purpose: the password belongs in the user's own pgpass.conf.
FORWARDED = ("SFR_VECTOR_BACKEND", "SFR_VECTOR_FALLBACK", "SFR_PCBS_BACKEND", "SFR_PCBS_FALLBACK", "SFR_RAG_BACKEND", "SFR_RAG_FALLBACK", "PGHOST", "PGPORT", "PGDATABASE", "PGUSER")
ENV_VARS = ("SFR_MODEL_CACHE", "FASTEMBED_CACHE_PATH")
DEFAULT_APP_DIR = "fastembed_cache"
PROVISION_HINT = "python scripts/provision_rag_model.py"


class ModelUnavailable(RuntimeError):
    """The embedding model is not provisioned in the resolved cache folder (or cannot be loaded)."""

    def __init__(self, message: str, cache_dir: Path, cache_source: str):
        super().__init__(message)
        self.cache_dir, self.cache_source = cache_dir, cache_source


def platform_default() -> Path:
    from platformdirs import user_cache_dir
    return Path(user_cache_dir(DEFAULT_APP_DIR, appauthor=False, opinion=False))


def resolve_cache_dir(environ=None) -> tuple[Path, str]:
    """(folder, where it came from): the first non-empty variable of ENV_VARS, else the platform default."""
    env = os.environ if environ is None else environ
    for name in ENV_VARS:
        value = (env.get(name) or "").strip()
        if value:
            return Path(os.path.expandvars(os.path.expanduser(value))), name
    return platform_default(), "platform_default"


def describe(cache_dir: Path, source: str) -> str:
    """Text safe to show to a client: the variable name or 'platform user cache', never the home path."""
    return f"${source}" if source in ENV_VARS else "the platform user cache folder (fastembed_cache)"


def client_env(base: dict | None = None, environ=None, offline: bool = True) -> dict:
    """The `env` block an MCP stdio client must pass to the server (contract above).

    `SFR_MODEL_CACHE` = the folder resolved in THIS process (never the subprocess's own platform
    default); `HF_HUB_OFFLINE=1` (default) so a user request can never trigger a download."""
    cache_dir, _ = resolve_cache_dir(environ)
    env = dict(base or {})
    env["SFR_MODEL_CACHE"] = str(cache_dir)
    if offline:
        env["HF_HUB_OFFLINE"] = "1"
    source = os.environ if environ is None else environ
    env.update({k: source[k] for k in FORWARDED if source.get(k)})
    return env
