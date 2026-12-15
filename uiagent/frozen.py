"""Running as one exe (PyInstaller, `build-exe.ps1`) or from source: how uiagent starts itself again.

From source a child is `python -m uiagent <cmd>`; frozen there is no Python, so it is `uiagent.exe <cmd>`,
and a Python Script file runs through the exe's `run-py` subcommand."""
from __future__ import annotations

import sys

FROZEN = bool(getattr(sys, "frozen", False))


def build_info() -> dict:
    """{"commit": "<short hash> <subject>", "built": "<UTC time>"} baked in by build-exe.ps1, else {} (from source)."""
    try:
        from . import _buildinfo  # type: ignore[attr-defined]  # generated, not committed
    except ImportError:
        return {}
    return {"commit": getattr(_buildinfo, "COMMIT", ""), "built": getattr(_buildinfo, "BUILT", "")}


def version_line() -> str:
    """What `uiagent --version` prints: the commit the code is (exe: baked in; source: git) and how it runs."""
    from .runlog import commit
    info = build_info()
    built = f", built {info['built']}" if info.get("built") else ""
    return f"uiagent {commit() or '<unknown commit>'} ({'exe' if FROZEN else 'source'}{built})"


def self_command(*args: str) -> list:
    """The command line that runs `uiagent <args>`."""
    return [sys.executable, *args] if FROZEN else [sys.executable, "-m", "uiagent", *args]


def python_command(path: str) -> list:
    """The command line that runs a Python file (a hand-written or generated Script)."""
    return [sys.executable, "run-py", path] if FROZEN else [sys.executable, path]
