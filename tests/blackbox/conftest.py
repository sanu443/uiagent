"""The black-box suite's options, the check of the exe, and the `box` fixture. Guide: docs/blackbox-tests.md.

    py -3 -m pytest tests/blackbox                      # every group, on dist\\uiagent\\uiagent.exe
    py -3 -m pytest tests/blackbox --group reading      # one group (a file test_<group>.py); repeat or comma-separate
    py -3 -m pytest tests/blackbox --exe D:\\x\\uiagent.exe --keep
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest

from . import procs
from .box import ROOT, Box, exe_problem, sweep

HERE = Path(__file__).resolve().parent
_kept = []


def pytest_addoption(parser):
    g = parser.getgroup("uiagent black-box")
    g.addoption("--exe", default=str(ROOT / "dist" / "uiagent" / "uiagent.exe"),
                help="the uiagent.exe to test, with its _internal folder beside it (default dist\\uiagent\\uiagent.exe)")
    g.addoption("--group", action="append", default=[], help="run only this group (test_<group>.py); repeatable")
    g.addoption("--keep", action="store_true", help="keep every test's folder, also when it passed")
    g.addoption("--runs-root", default=str(Path(tempfile.gettempdir()) / "uiagent-bb"),
                help="where the tests' folders go (default %%TEMP%%\\uiagent-bb)")


def groups() -> list:
    return sorted(p.stem[5:] for p in HERE.glob("test_*.py"))


def _ours(item) -> bool:
    return HERE in Path(str(item.path)).resolve().parents


def pytest_collection_modifyitems(config, items):
    wanted = {g.strip() for x in config.getoption("--group") for g in x.split(",") if g.strip()}
    if wanted - set(groups()):
        raise pytest.UsageError(f"no such group: {sorted(wanted - set(groups()))}; the groups are {groups()}")
    keep, drop = [], []
    for item in items:
        mine = _ours(item)
        if mine and (wanted and item.path.stem[5:] not in wanted
                     or item.get_closest_marker("selfcheck") and not os.environ.get("UIAGENT_BB_SELFCHECK")):
            drop.append(item)
        else:
            keep.append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_configure(config):
    config.addinivalue_line("markers", "selfcheck: runs only inside the suite's own checks (UIAGENT_BB_SELFCHECK=1)")


def pytest_collection_finish(session):
    if not any(_ours(i) for i in session.items):
        return
    head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True).stdout.strip()
    problem = exe_problem(Path(session.config.getoption("--exe")), head)
    if problem:
        pytest.exit("uiagent black-box suite: " + problem, returncode=1)
    root = Path(session.config.getoption("--runs-root"))
    left = sweep(root)                                     # boxes of an earlier run that was killed or stopped
    if left:
        pytest.exit(f"uiagent black-box suite: an earlier run left processes it could not end: {left}", returncode=1)
    run = root / f"{time.strftime('%m%d-%H%M%S')}-{os.getpid()}"
    run.mkdir(parents=True)
    (run / "owner.json").write_text(json.dumps({"process": procs.record(os.getpid())}), encoding="utf-8")
    session.config._bb_run = run


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    rep = yield
    setattr(item, "rep_" + rep.when, rep)
    folder = getattr(item, "_bb_folder", None)
    if folder and rep.failed:
        rep.sections.append(("uiagent black-box", f"kept: {folder}"))
    return rep


@pytest.fixture
def exe(request) -> Path:
    """The exe under test (`--exe`), checked at the start of the run."""
    return Path(request.config.getoption("--exe"))


@pytest.fixture
def box(request):
    """This test's Box (tests/blackbox/box.py): its own folder, exe copy, data, desktop and port. Closed afterwards;
    the folder is removed when the test passed, else kept and printed."""
    config = request.config
    name = re.sub(r"[^\w.-]+", "_", request.node.name)[:48]
    folder = config._bb_run / name
    n = 1
    while folder.exists():
        n += 1
        folder = config._bb_run / f"{name}-{n}"
    request.node._bb_folder = folder
    b = Box(folder, Path(config.getoption("--exe")), ROOT / "AGENT_MANUAL.md")
    yield b
    problems = b.close()
    failed = any(getattr(request.node, "rep_" + w, None) and getattr(request.node, "rep_" + w).failed for w in ("setup", "call"))
    if failed or problems or config.getoption("--keep"):
        _kept.append(folder)
    else:
        remove(folder)
    assert not problems, f"the Box did not close cleanly ({folder}): {problems}"


def remove(folder: Path, seconds: float = 20):
    """Remove a passed test's folder. A process of the Box that is still ending (the engine after its stop) holds its
    files for a moment, so try again for a while instead of leaving a copy of the exe behind."""
    end = time.monotonic() + seconds
    while True:
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists() or time.monotonic() > end:
            return
        time.sleep(1)


def pytest_terminal_summary(terminalreporter, config):
    run = getattr(config, "_bb_run", None)
    if _kept:
        terminalreporter.section("uiagent black-box: kept folders (run log, trees, commands.log)")
        for f in _kept:
            terminalreporter.write_line(str(f))
    if run and run.exists() and not [x for x in run.iterdir() if x.name != "owner.json"]:
        shutil.rmtree(run, ignore_errors=True)
