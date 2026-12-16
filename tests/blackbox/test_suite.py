"""Group "suite": the suite's own promises. No test file imports uiagent; a Box reaches no Python and no repo; a missing
or old exe stops the run; cleaning up ends what the suite started and nothing else, also after a killed run; a failed
test keeps its folder and prints it."""
import ast
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from . import procs
from .box import BOOTSTRAP, CLI_EXCEPTIONS, CLI_GROUPS, ROOT, cli_starts_problem, exe_problem, find, sweep

HERE = Path(__file__).resolve().parent


def imports_uiagent(source: str) -> list:
    """The lines of a Python source that import uiagent (or load it by name)."""
    out = []
    for node in ast.walk(ast.parse(source)):
        names = []
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names = [node.module or ""]
        elif isinstance(node, ast.Call) and getattr(node.func, "attr", getattr(node.func, "id", "")) in (
                "import_module", "__import__") and node.args and isinstance(node.args[0], ast.Constant):
            names = [str(node.args[0].value)]
        if any(n == "uiagent" or n.startswith("uiagent.") for n in names):
            out.append(node.lineno)
    return out


def test_no_test_file_imports_uiagent():
    found = {p.name: imports_uiagent(p.read_text(encoding="utf-8")) for p in HERE.glob("*.py")}
    assert {k: v for k, v in found.items() if v} == {}


def test_an_import_of_uiagent_is_found():
    planted = ("import os\nimport uiagent\nfrom uiagent.session import Session\nimport importlib\n"
               "importlib.import_module('uiagent.tree')\nfrom . import box\nimport uiagents_are_fine\n")
    assert imports_uiagent(planted) == [2, 3, 5]


def test_a_box_reaches_no_python_and_no_repo(box):
    env = box.env()
    assert not any(k.upper().startswith("PYTHON") or k.upper() == "VIRTUAL_ENV" for k in env)
    for program in ("py", "python", "python3", "pythonw", "git"):
        r = subprocess.run(["cmd.exe", "/d", "/c", "where", program], env=env, cwd=box.dir, capture_output=True, text=True)
        assert r.returncode != 0, f"{program} is reachable: {r.stdout}"
    assert ROOT not in box.dir.parents and box.dir not in ROOT.parents
    assert box.exe.parent == box.dir and (box.dir / "AGENT_MANUAL.md").read_bytes() == (ROOT / "AGENT_MANUAL.md").read_bytes()
    assert (box.dir / "_internal").is_dir()             # the folder build's own copy: the Box runs nothing from dist\
    own = [env[k] for k in ("LOCALAPPDATA", "UIAGENT_STUDIO_DIR", "UIAGENT_MODEL_DIR", "UIAGENT_DOCS_ROOT", "UIAGENT_MAP_DIR",
                            "UIAGENT_LOG", "UIAGENT_WORKSPACE")]
    assert all(box.dir in Path(x).parents for x in own)
    assert env["UIAGENT_STUDIO_PORT"] == "0" and env["UIAGENT_DESKTOP"].startswith("uiagent-bb-")
    assert "uiagent" in box.run("--version").out


def test_a_missing_or_old_exe_says_what_to_do(tmp_path):
    head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True).stdout.strip()
    missing = exe_problem(tmp_path / "uiagent.exe", head)
    assert "No uiagent.exe" in missing and "build-exe.ps1" in missing

    def fake(line):
        f = tmp_path / f"fake{len(list(tmp_path.iterdir()))}.cmd"
        f.write_text(f"@echo {line}\n", encoding="ascii")
        return f
    old = exe_problem(fake("uiagent 0123456 Older work (exe, built 2026-01-01 10:00 UTC)"), head)
    assert "0123456" in old and "rebuild" in old and "build-exe.ps1" in old
    assert "not an exe's version line" in exe_problem(fake(f"uiagent {head[:7]} Now (source)"), head)
    assert exe_problem(fake(f"uiagent {head[:7]} Now (exe, built 2026-12-16 10:00 UTC)"), head) is None


def test_the_box_starts_the_builds_engine_once_on_its_desktop_and_ends_it(box):
    """`box.api`: one engine for the Box's data folder, from its copy of the build, on its hidden desktop, on a free port;
    the contract's checks hold; `close` ends it."""
    info = box.api.get("/api/engine")
    assert info["desktop"] == box.desktop and Path(info["data_dir"]).samefile(box.data / "studio") and info["started_by"] == "command"
    assert info["version"].split()[1] in box.run("--version").out and info["api"] == box.api.get("/api/state")["api"]
    assert box.api.get("/api/engine")["pid"] == info["pid"] and box.api.url == info["url"]       # the same one, once
    assert not info["url"].endswith(":8770")                                                  # port 0: a free one
    refused = box.api.post("/api/settings", {"provider": "claude"}, ok=403, headers={"X-Studio": ""})
    assert "X-Studio" in refused["error"]
    pid = procs.record(info["pid"])
    assert box.close() == []
    assert not procs.alive(pid) and not (box.data / "studio" / "engine.json").exists()


def test_closing_ends_what_the_box_started_and_nothing_else(box):
    """A process of the same program (powershell.exe, as the demo app) started outside the Box survives. The engine and
    what it started (the Witness's read session) end too."""
    foreign = subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", "Start-Sleep 300"],
                               creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        app = box.demo()
        ours = procs.record(app.pid)
        witness = box.witness(window=app.window)
        with witness:
            witness.until(lambda x: find(x, id="add"))
            engine = procs.record(box.api.get("/api/engine")["pid"])
            family = procs.descendants([engine])
            assert family, "the Witness's read session is a process of the engine"
            assert box.close() == []
        assert not procs.alive(ours) and not procs.alive(engine) and not any(procs.alive(p) for p in family)
        assert foreign.poll() is None
    finally:
        foreign.kill()


def _child(test, root, tmp_path, exe, **env):
    """This file's TEST run by a pytest of its own, on its own runs root."""
    return subprocess.Popen([sys.executable, "-m", "pytest", f"{Path(__file__)}::{test}", "-q", "-p", "no:cacheprovider",
                             "--exe", str(exe), "--runs-root", str(root)], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                            env=dict(os.environ, UIAGENT_BB_SELFCHECK="1", BB_SAID=str(tmp_path / "said.json"), **env))


def test_only_the_command_line_groups_start_the_exe_for_a_command():
    """The rule `cli_starts_problem` keeps (applied to every test by the `box` fixture): outside the command-line groups a
    test starts the exe only for the Box's engine; every exception has a reason."""
    assert cli_starts_problem("test_reading.py", "t", [BOOTSTRAP]) is None
    said = cli_starts_problem("test_reading.py", "t", [BOOTSTRAP, ("snapshot", "--window", "x", "--background")])
    assert "snapshot --window x --background" in said and "API" in said
    assert cli_starts_problem("test_cli.py", "t", [("snapshot",)]) is None
    assert set(CLI_GROUPS) == {"test_cli.py", "test_mcp.py", "test_suite.py"}
    assert len(CLI_EXCEPTIONS) <= 3 and all(reason.strip() for reason in CLI_EXCEPTIONS.values())
    assert all((HERE / file).is_file() for file, _ in CLI_EXCEPTIONS)


def test_a_test_that_starts_the_exe_for_a_command_fails(tmp_path, exe):
    """The rule's test that must fail: a test of another group (as the fixture sees it) that runs a command fails, naming
    the command."""
    child = _child("test_selfcheck_runs_a_command", tmp_path / "runs", tmp_path, exe, BB_AS_FILE="test_reading.py")
    out = child.communicate(timeout=300)[0]
    assert child.returncode == 1, out
    assert "started the exe for 1 command(s) (--version)" in out and "API" in out, out


def test_a_killed_runs_apps_are_closed_by_the_next_run(tmp_path, exe):
    root = tmp_path / "runs"
    child = _child("test_selfcheck_starts_and_hangs", root, tmp_path, exe)
    run = procs.record(child.pid)
    said = tmp_path / "said.json"
    try:
        end = time.monotonic() + 240
        while not said.exists():
            assert child.poll() is None and time.monotonic() < end, child.stdout.read() if child.poll() is not None else "timed out"
            time.sleep(0.5)
    finally:
        procs.end_all([run])                     # killed: no teardown, no clean-up of its own
    app = tuple(json.loads(said.read_text())["app"])
    assert procs.alive(app), "the app should outlive the killed run (else this test proves nothing)"
    assert sweep(root) == []
    assert not procs.alive(app)
    assert not list(root.glob("*/*/running.json"))


def test_a_failed_test_keeps_its_folder_and_prints_it(tmp_path, exe):
    root = tmp_path / "runs"
    child = _child("test_selfcheck_fails", root, tmp_path, exe)
    out = child.communicate(timeout=600)[0]
    assert child.returncode == 1, out
    kept = [line.split("kept: ", 1)[1].strip() for line in out.splitlines() if "kept: " in line]
    assert kept, out
    folder = Path(kept[0])
    assert str(folder) in out.split("kept folders", 1)[1]
    trees = list((folder / "trees").glob("*.jsonl"))
    assert trees and json.loads(trees[0].read_text(encoding="utf-8").splitlines()[0])["event"] == "tree"
    assert "snapshot" in (folder / "commands.log").read_text(encoding="utf-8")
    app = tuple(json.loads((tmp_path / "said.json").read_text())["app"])
    assert not procs.alive(app) and not (folder / "running.json").exists()        # closed all the same



def test_the_report_names_the_build_each_test_and_whether_the_llm_group_ran(tmp_path, exe):
    """`--report FILE` (what publish-release.ps1 reads): the build's --version line, every test with its outcome and the
    reason of a skip or failure, and the LLM group's mode on this build ("not run" without --llm / --llm-fake)."""
    report = tmp_path / "report.json"
    child = subprocess.Popen([sys.executable, "-m", "pytest", f"{Path(__file__)}::test_an_import_of_uiagent_is_found",
                              f"{Path(__file__)}::test_selfcheck_skips", f"{Path(__file__)}::test_selfcheck_fails_alone",
                              "-q", "-p", "no:cacheprovider", "--exe", str(exe), "--runs-root", str(tmp_path / "runs"),
                              "--report", str(report)], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", env=dict(os.environ, UIAGENT_BB_SELFCHECK="1"))
    out = child.communicate(timeout=300)[0]
    assert child.returncode == 1, out
    rep = json.loads(report.read_text(encoding="utf-8"))
    version = subprocess.run([str(exe), "--version"], capture_output=True, text=True).stdout.strip()
    assert rep["version"] == version and rep["exe"] == str(exe)
    by = {t["test"].split("::")[-1]: t for t in rep["tests"]}
    assert by["test_an_import_of_uiagent_is_found"]["outcome"] == "passed"
    assert by["test_selfcheck_skips"]["outcome"] == "skipped" and "not installed" in by["test_selfcheck_skips"]["reason"]
    assert by["test_selfcheck_fails_alone"]["outcome"] == "failed" and "on purpose" in by["test_selfcheck_fails_alone"]["reason"]
    assert all(t["group"] == "suite" for t in rep["tests"])
    assert (rep["passed"], rep["failed"], rep["skipped"]) == (1, 1, 1)
    assert rep["llm"] == {"mode": "not run", "tries": []}

@pytest.mark.selfcheck
def test_selfcheck_starts_and_hangs(box):
    app = box.demo()
    Path(os.environ["BB_SAID"]).write_text(json.dumps({"app": procs.record(app.pid)}))
    time.sleep(600)


@pytest.mark.selfcheck
def test_selfcheck_fails(box):
    app = box.demo()
    Path(os.environ["BB_SAID"]).write_text(json.dumps({"app": procs.record(app.pid)}))
    with box.witness(window=app.window) as w:
        w.until(lambda x: find(x, id="add"))
    box.api.post("/api/read/snapshot", {"window": app.window, "background": True})
    assert False, "this test fails on purpose"


@pytest.mark.selfcheck
def test_selfcheck_runs_a_command(box):
    box.run("--version")


@pytest.mark.selfcheck
def test_selfcheck_skips():
    pytest.skip("Notepad++ is not installed at C:\\nowhere (a skip the report must name)")


@pytest.mark.selfcheck
def test_selfcheck_fails_alone():
    assert False, "this test fails on purpose"
