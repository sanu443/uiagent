# PyInstaller spec of the release, run by build-exe.ps1 (not by hand: that script makes the entry scripts, bridge.exe and
# uiagent\_buildinfo.py first). One folder build, dist\uiagent\:
#   uiagent.exe          console program: every command and the MCP server
#   uiagent-studio.exe   the same code as a window program with no console (its entry sets frozen.STUDIO_EXE)
#   _internal\           Python, the libraries, uiagent's code and data, shared by both exes
# A folder build starts in ~0.3 s where a one-file exe took ~1.8 s to unpack itself each time (docs/release.md, "Start time").
import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = SPECPATH                                  # noqa: F821 (given by PyInstaller)
VENV = os.path.join(ROOT, ".build-venv")

hidden = collect_submodules("uiagent") + collect_submodules("pywinauto") + collect_submodules("comtypes")
datas = [(os.path.join(ROOT, "uiagent", "studio", "static"), "uiagent/studio/static"),
         (os.path.join(ROOT, "uiagent", "studio", "sample"), "uiagent/studio/sample"),
         (os.path.join(ROOT, "uiagent", "explore", "uia_bridge"), "uiagent/explore/uia_bridge"),
         (os.path.join(ROOT, "build", "bridge", "bridge.exe"), "uiagent/explore/uia_bridge"),
         (os.path.join(ROOT, "workspace", "apps"), "workspace/apps")]


def program(entry, name, console):
    a = Analysis([os.path.join(VENV, entry)], pathex=[ROOT], datas=datas, hiddenimports=hidden)   # noqa: F821
    exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name=name, console=console,     # noqa: F821
              upx=False)
    return [exe, a.binaries, a.datas]


parts = program("uiagent_entry.py", "uiagent", True) + program("uiagent_studio_entry.py", "uiagent-studio", False)
COLLECT(*parts, upx=False, name="uiagent")      # noqa: F821
