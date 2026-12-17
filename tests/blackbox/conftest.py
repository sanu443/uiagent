"""The black-box suite's options, the check of the exe, and the `box` fixture. Guide: docs/blackbox-tests.md.

    py -3 -m pytest tests/blackbox                      # every group, on dist\\uiagent\\uiagent.exe
    py -3 -m pytest tests/blackbox --group reading      # one group (a file test_<group>.py); repeat or comma-separate
    py -3 -m pytest tests/blackbox --exe D:\\x\\uiagent.exe --keep
    py -3 -m pytest tests/blackbox --group llm --llm-fake   # the LLM group on fakes: no LLM
    py -3 -m pytest tests/blackbox --group llm --llm        # the LLM group's real LLM tests (cost the plan): only when asked
    py -3 -m pytest tests/blackbox --report suite.json      # also a JSON report: the build, each test, the LLM group's mode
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
from .box import ROOT, Box, cli_starts_problem, exe_problem, sweep
from .llm import Sides, messages_sent

HERE = Path(__file__).resolve().parent
_kept = []
_tries = []         # the LLM group's tries: (test, try, passed, reason, folder, calls)
_outcomes = {}      # nodeid -> {test, group, outcome, reason, seconds, llm}: for --report


def pytest_addoption(parser):
    g = parser.getgroup("uiagent black-box")
    g.addoption("--exe", default=str(ROOT / "dist" / "uiagent" / "uiagent.exe"),
                help="the uiagent.exe to test, with its _internal folder beside it (default dist\\uiagent\\uiagent.exe)")
    g.addoption("--group", action="append", default=[], help="run only this group (test_<group>.py); repeatable")
    g.addoption("--keep", action="store_true", help="keep every test's folder, also when it passed")
    g.addoption("--runs-root", default=str(Path(tempfile.gettempdir()) / "uiagent-bb"),
                help="where the tests' folders go (default %%TEMP%%\\uiagent-bb)")
    g.addoption("--llm", action="store_true", help="also run the tests that call an LLM (group llm; they cost the plan)")
    g.addoption("--llm-fake", action="store_true", help="run the LLM tests with a fake user and provider (no LLM)")
    g.addoption("--llm-model", default="sonnet", help="the Claude model of both sides (default sonnet)")
    g.addoption("--report", default=None, help="write a JSON report here: the build's --version, every test's outcome "
                                                "(with the reason of a skip or failure), the LLM group's mode and tries")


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
        llm = item.get_closest_marker("llm") and not (config.getoption("--llm") or config.getoption("--llm-fake"))
        if mine and (wanted and item.path.stem[5:] not in wanted or llm
                     or item.get_closest_marker("selfcheck") and not os.environ.get("UIAGENT_BB_SELFCHECK")):
            drop.append(item)
        else:
            keep.append(item)
    if drop:
        config.hook.pytest_deselected(items=drop)
        items[:] = keep


def pytest_configure(config):
    config.addinivalue_line("markers", "selfcheck: runs only inside the suite's own checks (UIAGENT_BB_SELFCHECK=1)")
    config.addinivalue_line("markers", "llm: calls an LLM; runs only with --llm (or --llm-fake: fakes instead)")


def pytest_collection_finish(session):
    if not any(_ours(i) for i in session.items):
        return
    head = subprocess.run(["git", "-c", "safe.directory=*", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True).stdout.strip()
    problem = exe_problem(Path(session.config.getoption("--exe")), head)
    if problem:
        pytest.exit("uiagent black-box suite: " + problem, returncode=1)
    session.config._bb_version = subprocess.run([session.config.getoption("--exe"), "--version"], capture_output=True,
                                                text=True, timeout=120).stdout.strip()
    root = Path(session.config.getoption("--runs-root"))
    workers = getattr(session.config, "_parallel", None)     # tests/parallel.py: one worker sweeps for all
    left = sweep(root) if workers is None or workers.claim("sweep") else []       # boxes of an earlier run that was killed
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
    if _ours(item):
        _note(item, rep)
    folder = getattr(item, "_bb_folder", None)
    if folder and rep.failed:
        rep.sections.append(("uiagent black-box", f"kept: {folder}"))
    return rep


def _note(item, rep):
    """One phase's outcome into the report: a test is failed when any phase failed, skipped when its setup skipped."""
    o = _outcomes.setdefault(item.nodeid, {"test": item.nodeid, "group": item.path.stem[5:], "outcome": "passed",
                                           "reason": "", "seconds": 0.0, "llm": bool(item.get_closest_marker("llm"))})
    o["seconds"] = round(o["seconds"] + rep.duration, 1)
    if rep.skipped and o["outcome"] == "passed":
        o["outcome"] = "skipped"
        o["reason"] = str(rep.longrepr[2] if isinstance(rep.longrepr, tuple) else rep.longrepr).removeprefix("Skipped: ")
    elif rep.failed:
        crash = getattr(getattr(rep.longrepr, "reprcrash", None), "message", None)
        said = (crash or (rep.longreprtext.strip().splitlines() or [""])[-1])[:500]
        o["reason"] = f"{o['reason']}\n{rep.when}: {said}" if o["outcome"] == "failed" else f"{rep.when}: {said}"
        o["outcome"] = "failed"


def pytest_sessionfinish(session, exitstatus):
    path = session.config.getoption("--report")
    if not path:
        return
    c = session.config
    tests = list(_outcomes.values())
    ran_llm = any(t["llm"] and t["outcome"] != "skipped" for t in tests)
    mode = "not run" if not ran_llm else "fake" if c.getoption("--llm-fake") else "real"
    report = {"exe": c.getoption("--exe"), "version": getattr(c, "_bb_version", None), "exit": int(exitstatus),
              "tests": tests, **{k: sum(t["outcome"] == k for t in tests) for k in ("passed", "failed", "skipped")},
              "llm": {"mode": mode, "tries": [{"test": t, "try": n, "passed": ok, "reason": reason, "calls": calls}
                                              for t, n, ok, reason, _, calls in _tries]}}
    Path(path).write_text(json.dumps(report, indent=1), encoding="utf-8")


@pytest.fixture
def exe(request) -> Path:
    """The exe under test (`--exe`), checked at the start of the run."""
    return Path(request.config.getoption("--exe"))


def _new_box(config, name) -> Box:
    name = re.sub(r"[^\w.-]+", "_", name)[:48]
    folder = config._bb_run / name
    n = 1
    while folder.exists():
        n += 1
        folder = config._bb_run / f"{name}-{n}"
    return Box(folder, Path(config.getoption("--exe")), ROOT / "AGENT_MANUAL.md")


@pytest.fixture
def box(request):
    """This test's Box (tests/blackbox/box.py): its own folder, exe copy, data, desktop and port. Closed afterwards;
    the folder is removed when the test passed, else kept and printed."""
    config = request.config
    b = _new_box(config, request.node.name)
    folder = request.node._bb_folder = b.dir
    yield b
    file = request.node.path.name
    if os.environ.get("UIAGENT_BB_SELFCHECK") and os.environ.get("BB_AS_FILE"):    # the suite's check of this rule
        file = os.environ["BB_AS_FILE"]
    cli = cli_starts_problem(file, request.node.originalname, b.starts)
    problems = b.close()
    failed = any(getattr(request.node, "rep_" + w, None) and getattr(request.node, "rep_" + w).failed for w in ("setup", "call"))
    if failed or problems or cli or config.getoption("--keep"):
        _kept.append(folder)
    else:
        remove(folder)
    assert not problems, f"the Box did not close cleanly ({folder}): {problems}"
    assert not cli, cli


@pytest.fixture
def sides(request) -> Sides:
    """Who plays the user and Studio's provider in the LLM group: Claude on both sides (`--llm-model`), or fakes with
    `--llm-fake`."""
    c = request.config
    return Sides("fake", "fake", c.getoption("--llm-model")) if c.getoption("--llm-fake") else \
        Sides("claude", "claude", c.getoption("--llm-model"))


@pytest.fixture
def tries(request, sides):
    """`tries(body, minutes)`: run `body(box, deadline)` in a new Box, and once more in another new Box when it fails.
    Each try has `minutes`; a failed try's folder is kept (its transcripts, run logs, trees). The provider turns of a
    try are the messages stored in its chats (counted before the Box closes). The terminal summary says which try
    passed, why one failed, and each try's real LLM calls."""
    config, test = request.config, request.node.name

    def run(body, minutes):
        reasons = []
        for n in (1, 2):
            b = _new_box(config, f"{test[:42]}-try{n}")
            before = dict(sides.calls)
            try:
                body(b, time.monotonic() + minutes * 60)
                reason = None
            except pytest.skip.Exception:
                b.close()
                raise
            except Exception as e:                      # AssertionError and the rest
                reason = f"{type(e).__name__}: {e}"[:1500]
            if sides.real and b._api is not None:
                try:
                    sides.calls["provider turns"] += messages_sent(b)
                except Exception as e:                  # noqa: BLE001 - the engine gone: say so, don't guess
                    reason = (reason or "") + f" (turns not counted: {e!r})"
            problems = b.close()
            if problems and not reason:
                reason = f"the Box did not close cleanly: {problems}"
            calls = {k: v - before.get(k, 0) for k, v in sides.calls.items()}
            _tries.append((test, n, not reason, reason, b.dir, calls))
            if reason or config.getoption("--keep"):
                _kept.append(b.dir)
            else:
                remove(b.dir)
            if not reason:
                return n
            reasons.append(f"try {n}: {reason} (kept: {b.dir})")
        raise AssertionError("both tries failed:\n" + "\n".join(reasons))
    return run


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
    if _tries:
        terminalreporter.section("uiagent black-box: LLM tries")
        for test, n, ok, reason, folder, calls in _tries:
            terminalreporter.write_line(f"{test} try {n}: {'PASSED' if ok else 'FAILED'}; real LLM calls {calls}"
                                        + ("" if ok else f"; {reason[:300]}; kept {folder}"))
    if _kept:
        terminalreporter.section("uiagent black-box: kept folders (run log, trees, commands.log)")
        for f in _kept:
            terminalreporter.write_line(str(f))
    if run and run.exists() and not [x for x in run.iterdir() if x.name != "owner.json"]:
        shutil.rmtree(run, ignore_errors=True)
