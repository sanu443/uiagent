"""Which Backend and Agent Exploration uses when it runs outside tests (MCP tools, CLI).

- `UIAGENT_BACKEND`: `pywinauto` (default) or `bridge` (the .NET bridge, for PCs hit by A9).
- `UIAGENT_AGENT`: see `make_agent`. Unset or `none` → no agent: Survey and probe only.
"""
from __future__ import annotations

import os


def make_backend(pid: int):
    kind = os.environ.get("UIAGENT_BACKEND", "pywinauto").lower()
    if kind == "bridge":
        from .bridge import BridgeBackend
        return BridgeBackend(pid)
    from .backend import PywinautoBackend
    return PywinautoBackend(pid)


def make_agent():
    """The configured Agent, or None (Survey only)."""
    kind = os.environ.get("UIAGENT_AGENT", "none").lower()
    if kind in ("", "none", "0", "off"):
        return None
    from .llm import agent_from_env
    return agent_from_env(kind)
