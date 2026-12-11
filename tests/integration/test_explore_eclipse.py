r"""Exploration against a real Eclipse through the .NET bridge backend (works around A9).

Slow (minutes), so it runs only with UIAGENT_EXPLORE=1:
    $env:UIAGENT_EXPLORE=1; py -m pytest tests/integration/test_explore_eclipse.py -s
Eclipse is found via UIAGENT_ECLIPSE; a running instance is reused, else one is started on a
throwaway workspace (.eclipse-explore-ws).
"""
import csv
import json
import os
import subprocess
import time

import pytest

from uiagent.explore import Budget, explore
from uiagent.explore.crawler import DENY

from .conftest import ECLIPSE, ROOT

pytestmark = [pytest.mark.desktop, pytest.mark.eclipse,
              pytest.mark.skipif(os.environ.get("UIAGENT_EXPLORE") != "1", reason="set UIAGENT_EXPLORE=1")]

PROFILE = ROOT / "profiles" / "eclipse.json"


def eclipse_pid():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq eclipse.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    rows = [r for r in csv.reader(out.splitlines()) if r and r[0].lower() == "eclipse.exe"]
    return int(rows[0][1]) if rows else None


@pytest.fixture(scope="module")
def backend():
    from uiagent.explore.bridge import BridgeBackend
    pid, proc = eclipse_pid(), None
    if pid is None:
        if not ECLIPSE.exists():
            pytest.skip(f"Eclipse not found at {ECLIPSE} (set UIAGENT_ECLIPSE)")
        proc = subprocess.Popen([str(ECLIPSE), "-data", str(ROOT / ".eclipse-explore-ws"), "-nosplash"])
        for _ in range(90):
            time.sleep(2)
            pid = eclipse_pid()
            if pid:
                break
        time.sleep(25)          # let the workbench finish restoring
    b = BridgeBackend(pid)
    yield b
    b.close()
    if proc is not None:
        proc.terminate()


def test_survey_records_the_key_dialogs_and_fires_nothing_denied(backend, tmp_path):
    rep = explore("eclipse", backend, models=tmp_path, profile=PROFILE, budget=Budget(actions=40, depth=2, seconds=900))
    print(json.dumps({k: rep[k] for k in ("states_found", "transitions", "actions", "replays", "elapsed_s", "stopped")}))
    assert rep["stuck"] is None
    g = json.loads(tmp_path.joinpath("eclipse", "graph.json").read_text(encoding="utf-8"))
    titles = {s["title"] for s in g["states"].values()}
    assert {"New Java Project", "New Java Class", "Preferences"} <= titles
    allow = json.loads(PROFILE.read_text(encoding="utf-8")).get("allow")
    import re
    for t in g["transitions"]:
        label = t["action"].get("path") or t["action"].get("label") or ""
        if t["action"]["do"] in ("menu", "invoke") and DENY.search(label):
            assert allow and re.search(allow, label, re.I), f"denied item fired: {label}"
    assert [w.name for w in backend.snapshot().children] == ["Eclipse SDK"]     # every dialog dismissed
