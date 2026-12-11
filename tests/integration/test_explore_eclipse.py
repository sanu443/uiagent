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


GOAL = "create a Java project"


def test_goal_create_java_project_becomes_a_verified_capability(tmp_path):
    """Ticket 13: Survey + Goal with the real agent, then Practice in the scratch-workspace Sandbox.

    Needs UIAGENT_AGENT (docs/app-model.md#real-agent) besides UIAGENT_EXPLORE=1. Restarts Eclipse on
    %LOCALAPPDATA%\\uiagent\\sandbox\\eclipse-ws (a copy of the template) and stops it at the end.
    """
    import re
    import shutil
    from uiagent.explore import practice
    from uiagent.explore.bridge import BridgeBackend
    from uiagent.explore.config import make_agent
    from uiagent.explore.practice import WinProcs, WorkspaceSandbox

    agent = make_agent()
    if agent is None:
        pytest.skip("set UIAGENT_AGENT (cli, http or auto) for the real agent")
    if not ECLIPSE.exists():
        pytest.skip(f"Eclipse not found at {ECLIPSE} (set UIAGENT_ECLIPSE)")
    prof = json.loads(PROFILE.read_text(encoding="utf-8"))
    spec = prof["sandbox"]
    tpl = __import__("pathlib").Path(os.path.expandvars(spec["template"]))
    if not tpl.exists():
        shutil.copytree(ROOT / ".eclipse-explore-ws", tpl, ignore=shutil.ignore_patterns(".lock"))
    b = BridgeBackend(None)              # always our own instance: the Sandbox never stops a user's Eclipse
    sandbox = WorkspaceSandbox(spec, b, exe=str(ECLIPSE))
    try:
        sandbox.reset()                                        # Eclipse now runs on the scratch workspace
        rep = explore("eclipse", b, agent=agent, models=tmp_path, profile=PROFILE, goal=GOAL,
                      budget=Budget(actions=25, depth=2, seconds=900))
        prac = practice("eclipse", b, agent, GOAL, models=tmp_path, profile=PROFILE, retries=2, timeout=20)
        run = {"exploration": {k: rep.get(k) for k in ("states_found", "transitions", "actions", "replays",
                                                       "triage_calls", "items_pruned", "describe_calls",
                                                       "tokens", "agent_errors", "elapsed_s", "stuck")},
               "practice": prac}
        print(json.dumps(run, indent=1, default=str))
        (tmp_path / "eclipse" / "runs" / "ticket13.json").write_text(json.dumps(run, indent=1, default=str))
        caps = list((tmp_path / "eclipse" / "capabilities").glob("*.json"))
        assert caps, "no Capability written"
        cap = json.loads(caps[0].read_text(encoding="utf-8"))
        assert cap["status"] == "verified", cap.get("last_failure")
        assert any("treeitem" in p["target"] for p in cap["postcondition"])
        g = json.loads((tmp_path / "eclipse" / "graph.json").read_text(encoding="utf-8"))
        pruned = {(i["state"], i["label"]) for i in g["frontier"].values()
                  if i["status"] == "pruned" and i.get("goal") == GOAL}
        assert pruned, "Triage pruned nothing"
        fired = {(t["from"], t["action"].get("path") or t["action"].get("label")) for t in g["transitions"]}
        assert not pruned & fired, f"pruned items were clicked: {pruned & fired}"
        sysre = re.compile(prof["system_windows"], re.I)
        assert not [s["title"] for s in g["states"].values() if sysre.search(s["title"] or "")]
        assert rep["stuck"] is None, f"stuck on {rep['stuck']}"
        assert not any(p.name != ".metadata" for p in tpl.iterdir()), "the template changed"
    finally:
        if b.pid:
            WinProcs().stop(b.pid)
        b.close()
