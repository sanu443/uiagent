"""Running as one exe (PyInstaller, `build-exe.ps1`) or from source: how uiagent starts itself again.

From source a child is `python -m uiagent <cmd>`; frozen there is no Python, so it is `uiagent.exe <cmd>`,
and a Python Script file runs through the exe's `run-py` subcommand."""
from __future__ import annotations

import sys

FROZEN = bool(getattr(sys, "frozen", False))


def self_command(*args: str) -> list:
    """The command line that runs `uiagent <args>`."""
    return [sys.executable, *args] if FROZEN else [sys.executable, "-m", "uiagent", *args]


def python_command(path: str) -> list:
    """The command line that runs a Python file (a hand-written or generated Script)."""
    return [sys.executable, "run-py", path] if FROZEN else [sys.executable, path]
