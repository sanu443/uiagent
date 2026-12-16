"""Running as a build (PyInstaller, `build-exe.ps1`) or from source: how uiagent starts itself again.

From source a child is `python -m uiagent <cmd>`; frozen there is no Python, so it is `uiagent.exe <cmd>`,
and a Python Script file runs through the exe's `run-py` subcommand.

A build makes two exes from one commit (build-exe.ps1): `uiagent.exe` (a console program: every command, the MCP server)
and `uiagent-studio.exe` (the same code as a window program, no console, for a person). The second sets `STUDIO_EXE` in
its entry script before anything else runs; `windowed_stdio` then gives it working stdin/stdout/stderr.

The release is a folder build (docs/release.md, "The build"): both exes share `_internal\` beside them, and a start is
one process. A one-file build (`ONEFILE`, not released) is two: the exe a caller starts unpacks itself to a temporary
folder and runs uiagent as its child; background.py ties that child to it."""
from __future__ import annotations

import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
STUDIO_EXE = False          # True in uiagent-studio.exe (its entry script sets it)


def unpacks_to_temp(meipass: str, executable: str) -> bool:
    """A one-file build: its code (`sys._MEIPASS`) is not in the exe's own folder but unpacked somewhere else."""
    return not Path(meipass).resolve().is_relative_to(Path(executable).resolve().parent)


ONEFILE = FROZEN and unpacks_to_temp(getattr(sys, "_MEIPASS", ""), sys.executable)


def build_info() -> dict:
    """{"commit": "<short hash> <subject>", "built": "<UTC time>"} baked in by build-exe.ps1, else {} (from source)."""
    try:
        from . import _buildinfo  # type: ignore[attr-defined]  # generated, not committed
    except ImportError:
        return {}
    return {"commit": getattr(_buildinfo, "COMMIT", ""), "built": getattr(_buildinfo, "BUILT", "")}


def kind() -> str:
    """How this uiagent runs: "source", "exe" (uiagent.exe) or "studio exe" (uiagent-studio.exe)."""
    return "studio exe" if STUDIO_EXE else "exe" if FROZEN else "source"


def version_line() -> str:
    """What `uiagent --version` prints: the commit the code is (exe: baked in; source: git) and how it runs. The two exes
    of one build print the same line but for `exe` / `studio exe`."""
    from .runlog import commit
    info = build_info()
    built = f", built {info['built']}" if info.get("built") else ""
    return f"uiagent {commit() or '<unknown commit>'} ({kind()}{built})"


def self_command(*args: str) -> list:
    """The command line that runs `uiagent <args>`."""
    return [sys.executable, *args] if FROZEN else [sys.executable, "-m", "uiagent", *args]


def python_command(path: str) -> list:
    """The command line that runs a Python file (a hand-written or generated Script)."""
    return [sys.executable, "run-py", path] if FROZEN else [sys.executable, path]


def windowed_stdio() -> None:
    """A window program (uiagent-studio.exe) gets None for the standard streams that it has no handle for. Give them one
    on the null device, so a print never fails."""
    import os
    for name, mode in (("stdin", "r"), ("stdout", "w"), ("stderr", "w")):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, mode, encoding="utf-8"))
