r"""The agent-authored Eclipse Script (agent-authored-scripts ticket 06), rerun from a fresh start, then the oracle.

The Scripts were written, tested and handed over by Studio Script chats' agents (one with the Copilot provider, one
with Claude); their published revisions and chats are kept in workspace/apps/eclipse/scripts/<id>/. This test starts a separate Eclipse on a fresh copy
of the Sandbox template workspace (never a running Eclipse: the user's own may be open), runs the published step
list on it through the native Backend, then checks the result independently by reading the UIA tree (read-only)
and the files on disk. Slow (about 3 minutes), so it runs only with UIAGENT_ECLIPSE_AUTHORED=1:

    $env:UIAGENT_ECLIPSE_AUTHORED=1; py -m pytest tests/integration/test_eclipse_authored.py -s

The template is %LOCALAPPDATA%\uiagent\sandbox\eclipse-template (profiles/eclipse.json); Eclipse is found via
UIAGENT_ECLIPSE. The oracle also runs on its own against any Eclipse showing a workspace folder:

    py tests/integration/test_eclipse_authored.py <workspace folder> [project] [greeting]
"""
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "workspace" / "apps" / "eclipse" / "scripts"
AUTHORED = {"set-up-a-small-java-project": "Copilot", "set-up-a-small-java-project-2": "Claude"}   # by provider
TEMPLATE = Path(os.path.expandvars(r"%LOCALAPPDATA%\uiagent\sandbox\eclipse-template"))
ECLIPSE = Path(os.environ.get("UIAGENT_ECLIPSE", r"C:\Users\Administrator\tools\eclipse\eclipse.exe"))
if str(ROOT) not in sys.path:              # run as a plain script (the oracle on its own)
    sys.path.insert(0, str(ROOT))

pytestmark = [pytest.mark.desktop, pytest.mark.eclipse,
              pytest.mark.skipif(os.environ.get("UIAGENT_ECLIPSE_AUTHORED") != "1",
                                 reason="set UIAGENT_ECLIPSE_AUTHORED=1")]


# ------------------------------------------------------------------------------ the oracle (read-only)

def _attach(ws: Path, timeout: float = 5) -> int:
    """The pid of the Eclipse whose window shows this workspace folder (its title starts with the folder name)."""
    from uiagent.session import Session
    import re
    return Session(learn=False).attach(window="^" + re.escape(ws.name) + " - ", process="eclipse.exe",
                                       timeout=timeout)["pid"]


def oracle(ws: Path, project: str = "ScriptDemo", greeting: str = "Hello from ScriptDemo!") -> list:
    """What is missing from the result, as plain sentences (empty = all there). Reads the UIA tree of the Eclipse
    showing `ws` (no action) and the project's files."""
    from uiagent.explore.backend import PywinautoBackend
    root = PywinautoBackend(_attach(ws)).snapshot()
    items = {}

    def walk(n, path):
        for c in n.children:
            p = path + [c.name] if c.role == "treeitem" else path
            if c.role == "treeitem":
                items["/".join(p)] = c
            walk(c, p)
    walk(root, [])
    missing = [f"the Package Explorer shows no {p}" for p in (
        project, f"{project}/src", f"{project}/src/app", f"{project}/src/app/Main.java", f"{project}/src/app.util",
        f"{project}/src/app.util/Text.java", f"{project}/docs", f"{project}/docs/README.txt") if p not in items]
    readme = ws / project / "docs" / "README.txt"
    lines = [x.strip() for x in readme.read_text(encoding="utf-8").splitlines() if x.strip()] if readme.is_file() else []
    if not readme.is_file():
        missing.append("docs/README.txt is not on disk")
    elif len(lines) != 1:
        missing.append(f"README.txt holds {len(lines)} lines, not one")
    elif not any(lines[0] in (n.value or "") for n in root.walk() if n.role in ("edit", "document")):
        missing.append(f"no editor shows README.txt's line {lines[0]!r}")
    files = {"src/app/Main.java": [f'System.out.println("{greeting}");', "package app;", "public static void main"],
             "src/app/util/Text.java": ["package app.util;", "public static"]}
    for rel, want in files.items():
        f = ws / project / rel
        text = f.read_text(encoding="utf-8") if f.is_file() else None
        if text is None:
            missing.append(f"{rel} is not on disk")
            continue
        missing += [f"{rel} lacks {w!r}" for w in want if w not in text]
    return missing


# ------------------------------------------------------------------------------ the test

def published(sid: str) -> dict:
    d = SCRIPTS / sid
    rev = json.loads((d / "published.json").read_text(encoding="utf-8")).get("revision")
    f = next(f for f in (d / "revisions").glob("*.json") if f.stem.isdigit() and int(f.stem) == rev)
    return json.loads(f.read_text(encoding="utf-8"))["script"]


@pytest.fixture
def sandbox_eclipse(tmp_path):
    """A fresh copy of the template workspace and an Eclipse started on it; both removed afterwards."""
    if not ECLIPSE.exists() or not TEMPLATE.exists():
        pytest.skip(f"needs Eclipse ({ECLIPSE}) and the Sandbox template ({TEMPLATE})")
    ws = tmp_path / f"uiaE2E{uuid.uuid4().hex[:6]}"
    shutil.copytree(TEMPLATE, ws)
    proc = subprocess.Popen([str(ECLIPSE), "-data", str(ws), "-nosplash"])
    try:
        _attach(ws, timeout=180)
        time.sleep(10)                     # let the workbench finish restoring
        yield ws, proc.pid
    finally:
        subprocess.run(["taskkill", "/F", "/PID", str(proc.pid)], capture_output=True)
        time.sleep(3)
        shutil.rmtree(ws, ignore_errors=True)


@pytest.mark.parametrize("sid", sorted(AUTHORED))
def test_the_published_script_builds_the_project_and_the_oracle_finds_it(sandbox_eclipse, sid):
    from uiagent import script as SC
    from uiagent.explore.backend import PywinautoBackend
    ws, pid = sandbox_eclipse
    assert _attach(ws) == pid
    values = {"project_name": "ScriptDemo", "greeting": "Hello from the integration test!", "project_path": str(ws)}
    events = list(SC.run(published(sid), values, PywinautoBackend(pid)))
    failed = [e for e in events if e["type"] == "step" and not e["ok"]]
    assert events[-1]["ok"], failed
    assert oracle(ws, "ScriptDemo", values["greeting"]) == []


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    problems = oracle(Path(args[0]), *args[1:3])
    print("\n".join(problems) if problems else "oracle: everything is there")
    sys.exit(1 if problems else 0)
