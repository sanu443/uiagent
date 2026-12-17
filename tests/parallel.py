"""Run pytest tests in several processes at once, without a pytest plugin package. Guide: docs/blackbox-tests.md "In parallel".

    py -3 tests/parallel.py -n 6 tests/unit -q
    py -3 tests/parallel.py -n 4 tests/blackbox --exe X --llm-fake --report suite.json

Every worker is a pytest that collects the same tests; before it runs one it claims it (a file made with O_EXCL in a shared
folder), so each test runs once, in whichever worker is free first. The slowest tests go first (times of the last run, kept
in %LOCALAPPDATA%\\uiagent-tests\\times.json). Tests that share something (`pytest.mark.together("name")`, or a file with a
module fixture that says `pytestmark = pytest.mark.together(...)`) are claimed as one unit and run in file order.

It never passes by accident: exit 0 only when every worker ended well and every collected test has an outcome, so a worker
that dies, or collects other tests than the rest, fails the run. `--report` files of the workers become one."""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMES = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "uiagent-tests" / "times.json"


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def claim(folder, key: str) -> bool:
    """True for the one process that asks first."""
    try:
        os.close(os.open(Path(folder) / hashlib.sha256(key.encode()).hexdigest(), os.O_CREAT | os.O_EXCL))
        return True
    except FileExistsError:
        return False


def units(items, times: dict) -> list:
    """[(key, [item, ...])], the slowest first; a test without a time counts as slow. `items`: (nodeid, together or None, item)."""
    by = {}
    for nodeid, together, item in items:
        by.setdefault(f"together:{together}" if together else nodeid, []).append((nodeid, item))
    cost = {k: sum(times.get(n, 60.0) for n, _ in v) for k, v in by.items()}
    return [(k, [i for _, i in by[k]]) for k in sorted(by, key=lambda k: (-cost[k], k))]


class Worker:
    """The pytest plugin of one worker: claims units and writes what it collected and each test's outcome to its file."""

    def __init__(self, folder: Path, number: int):
        self.claims, self.out, self.done = folder / "claims", folder / f"worker-{number}.json", {}
        self.times, self.collected = _read(TIMES, {}), []

    def claim(self, key):
        return claim(self.claims, key)

    def pytest_configure(self, config):
        config.addinivalue_line("markers", "together(name): tests/parallel.py runs the tests of one name in one process, in order")
        config._parallel = self

    def pytest_runtestloop(self, session):
        if session.testsfailed and not session.config.option.continue_on_collection_errors:
            raise session.Interrupted(f"{session.testsfailed} errors during collection")
        self.collected = [i.nodeid for i in session.items]
        marks = [(i.nodeid, m.args[0] if (m := i.get_closest_marker("together")) else None, i) for i in session.items]
        for key, items in units(marks, self.times):
            if not self.claim(key):
                continue
            for n, item in enumerate(items):        # the unit's last test tears everything down: the next unit may be any
                item.config.hook.pytest_runtest_protocol(item=item, nextitem=items[n + 1] if n + 1 < len(items) else None)
        return True
    pytest_runtestloop.tryfirst = True

    def pytest_runtest_logreport(self, report):
        d = self.done.setdefault(report.nodeid, {"outcome": "passed", "seconds": 0.0})
        d["seconds"] = round(d["seconds"] + report.duration, 2)
        if report.failed or report.skipped and d["outcome"] == "passed":
            d["outcome"] = report.outcome
        d["ended"] = report.when == "teardown"      # a test whose process died has no teardown: it did not pass
        self.save()

    def pytest_sessionfinish(self):
        self.save()

    def save(self):
        self.out.write_text(json.dumps({"collected": self.collected, "done": self.done}), encoding="utf-8")


def problems(workers: list, codes: list) -> list:
    """Why the run did not pass, from the workers' files and exit codes; [] when it passed."""
    said = []
    collected = {frozenset(w.get("collected", [])) for w in workers}
    if len(collected) != 1 or not next(iter(collected)):
        said.append("the workers did not collect the same tests (or none): " + ", ".join(str(len(c)) for c in collected))
    done = {}
    for w in workers:
        for t, d in w.get("done", {}).items():
            if t in done:
                said.append(f"ran twice: {t}")
            done[t] = d
    said += [f"FAILED {t}" for t, d in done.items() if d["outcome"] == "failed"]
    ended = {t for t, d in done.items() if d.get("ended")}
    said += [f"no outcome: {t}" for t in sorted(set().union(*collected) - ended)]
    said += [f"worker {n} ended with exit code {c}" for n, c in enumerate(codes) if c not in (0, 1, 5)]     # 5: it got no test
    if not said and any(c == 1 for c in codes):
        said.append(f"a worker failed: exit codes {codes}")
    return said


def merged(reports: list, code: int) -> dict:
    """One `--report` from the workers' (tests/blackbox/conftest.py writes them)."""
    tests = sorted((t for r in reports for t in r["tests"]), key=lambda t: t["test"])
    modes = {r["llm"]["mode"] for r in reports} - {"not run"}
    versions = {r["version"] for r in reports}
    return {"exe": reports[0]["exe"], "version": versions.pop() if len(versions) == 1 else None, "exit": code, "tests": tests,
            **{k: sum(t["outcome"] == k for t in tests) for k in ("passed", "failed", "skipped")},
            "llm": {"mode": modes.pop() if len(modes) == 1 else "mixed" if modes else "not run",
                    "tries": [x for r in reports for x in r["llm"]["tries"]]}}


def worker(folder: str, number: str, args: list) -> int:
    sys.path[0] = str(ROOT)                         # as `python -m pytest` from the repo, not this file's folder
    import pytest
    return int(pytest.main(args, plugins=[Worker(Path(folder), int(number))]))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    p.add_argument("-n", type=int, default=4, help="worker processes (default 4)")
    p.add_argument("--report", help="one JSON report of all workers (the black-box suite's --report)")
    a, args = p.parse_known_args(argv)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="uiagent-parallel-", ignore_cleanup_errors=True) as tmp:
        folder = Path(tmp)
        (folder / "claims").mkdir()
        run = []
        for n in range(a.n):
            more = ["--report", str(folder / f"report-{n}.json")] if a.report else []
            log = open(folder / f"log-{n}.txt", "wb")
            run.append((subprocess.Popen([sys.executable, __file__, "--worker", tmp, str(n), *args, *more], cwd=ROOT,
                                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT), log))
        try:
            codes = [w.wait() for w, _ in run]
        except KeyboardInterrupt:
            for w, _ in run:
                w.kill()
            raise
        for _, log in run:
            log.close()
        workers = [_read(folder / f"worker-{n}.json", {}) for n in range(a.n)]
        said = problems(workers, codes)
        done = {t: d for w in workers for t, d in w.get("done", {}).items()}
        if said:
            for n in range(a.n):
                text = (folder / f"log-{n}.txt").read_text(encoding="utf-8", errors="replace")
                if codes[n] not in (0, 5):
                    print(f"=== worker {n} (exit {codes[n]}) ===\n{text}")
        if a.report:
            reports = [r for r in (_read(folder / f"report-{n}.json", None) for n in range(a.n)) if r]
            if reports:
                Path(a.report).write_text(json.dumps(merged(reports, 1 if said else 0), indent=1), encoding="utf-8")
    if done:
        TIMES.parent.mkdir(parents=True, exist_ok=True)
        TIMES.write_text(json.dumps({**_read(TIMES, {}), **{t: d["seconds"] for t, d in done.items()}}), encoding="utf-8")
    count = {k: sum(d["outcome"] == k for d in done.values()) for k in ("passed", "failed", "skipped")}
    took, spent = time.monotonic() - start, sum(d["seconds"] for d in done.values())
    print("slowest: " + "; ".join(f"{d['seconds']:.0f} s {t.rsplit('::', 1)[-1]}"
                                  for t, d in sorted(done.items(), key=lambda x: -x[1]["seconds"])[:5]))
    for line in said:
        print(line)
    print(f"{count['passed']} passed, {count['failed']} failed, {count['skipped']} skipped in {took:.0f} s "
          f"({spent:.0f} s of tests in {a.n} processes): {'FAILED' if said else 'PASSED'}")
    return 1 if said else 0


if __name__ == "__main__":
    sys.exit(worker(sys.argv[2], sys.argv[3], sys.argv[4:]) if sys.argv[1:2] == ["--worker"] else main())
