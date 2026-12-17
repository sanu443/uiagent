import ctypes
import os
import subprocess
import sys
import time
import uuid
from ctypes import wintypes
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEMO = ROOT / "tests" / "fixtures" / "demo_app.ps1"
ECLIPSE = Path(os.environ.get("UIAGENT_ECLIPSE", r"C:\Users\Administrator\tools\eclipse\eclipse.exe"))


def cursor():
    p = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def on_hidden_desktop(file: str, desktop: str) -> int:
    """Run the tests of `file` (started as a program, with pytest's arguments) on the hidden desktop `desktop`."""
    from uiagent import background as B
    if B.name() != desktop or not B.hidden():
        os.environ["UIAGENT_DESKTOP"] = desktop
        return B.run(["run-py", file, *sys.argv[1:]], desktop=desktop)
    return pytest.main([file, "-q", "-p", "no:cacheprovider", *sys.argv[1:]])


@pytest.fixture
def demo():
    """A fresh instance of the WinForms demo app, attached in a new Session."""
    from uiagent.session import Session
    title = f"uiagent demo {uuid.uuid4().hex[:6]}"
    proc = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                             "-File", str(DEMO), "-Title", title])
    s = Session()
    s.attach(window="^" + title + "$", timeout=40)
    s.title = title
    yield s
    proc.kill()


@pytest.fixture(scope="session")
def eclipse():
    """Attach to a running Eclipse, or start one on a throwaway workspace."""
    from uiagent.session import Session, TargetError
    s = Session()
    try:
        s.attach(window="Eclipse IDE", process="eclipse.exe", timeout=1)
        yield s
        return
    except TargetError:
        pass
    if not ECLIPSE.exists():
        pytest.skip(f"Eclipse not found at {ECLIPSE} (set UIAGENT_ECLIPSE)")
    ws = ROOT / ".eclipse-test-workspace"
    proc = subprocess.Popen([str(ECLIPSE), "-data", str(ws), "-nosplash"])
    s.attach(window="Eclipse IDE", process="eclipse.exe", timeout=180)
    time.sleep(5)  # let the workbench finish restoring
    yield s
    proc.terminate()
