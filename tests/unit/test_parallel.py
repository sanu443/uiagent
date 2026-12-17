"""tests/parallel.py: several pytest processes share the tests; a run passes only when every test ran once and passed."""
import json
import subprocess
import sys

from tests import parallel as P

ROOT = P.ROOT


def go(tmp_path, files: dict, *args, n=3):
    """Run the runner on test files of a folder outside the repo: (exit code, output)."""
    folder = tmp_path / "t"
    folder.mkdir()
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")
    env = {**__import__("os").environ, "LOCALAPPDATA": str(tmp_path / "la"), "SEEN": str(tmp_path / "seen")}
    (tmp_path / "seen").mkdir()
    r = subprocess.run([sys.executable, str(ROOT / "tests" / "parallel.py"), "-n", str(n), str(folder), "-q", "-p",
                        "no:cacheprovider", f"--rootdir={folder}", *args], capture_output=True, text=True, env=env, timeout=120)
    return r.returncode, r.stdout + r.stderr


SEEN = """
import os, time, pathlib, pytest
def seen(name):
    with open(pathlib.Path(os.environ["SEEN"]) / f"{name}-{os.getpid()}", "x"): pass
"""


def test_every_test_runs_once_and_more_than_one_process_works(tmp_path):
    code, out = go(tmp_path, {"test_a.py": SEEN + "@pytest.mark.parametrize('i', range(12))\n"
                                                  "def test_x(i):\n    seen(i); time.sleep(0.3)\n"})
    ran = [f.name.split("-") for f in (tmp_path / "seen").iterdir()]
    assert code == 0 and "12 passed" in out and "PASSED" in out, out
    assert sorted(int(i) for i, _ in ran) == list(range(12)) and len({p for _, p in ran}) > 1


def test_tests_that_belong_together_run_in_one_process_in_order(tmp_path):
    body = SEEN + ("pytestmark = pytest.mark.together('one')\nstate = []\n"
                   "@pytest.fixture(scope='module')\ndef shared():\n    seen('setup')\n    yield 1\n"
                   + "".join(f"def test_{i}(shared):\n    assert len(state) == {i}; state.append({i}); time.sleep(0.1)\n" for i in range(5)))
    code, out = go(tmp_path, {"test_a.py": body, "test_b.py": "def test_other():\n    pass\n"})
    assert code == 0 and "6 passed" in out, out
    assert len(list((tmp_path / "seen").iterdir())) == 1                # the module fixture was set up once


def test_a_failure_fails_the_run_and_is_printed(tmp_path):
    code, out = go(tmp_path, {"test_a.py": "def test_ok():\n    pass\ndef test_bad():\n    assert 1 == 2, 'one is not two'\n"})
    assert code == 1 and "1 passed, 1 failed" in out and "one is not two" in out and "FAILED test_a.py::test_bad" in out, out


def test_a_worker_that_dies_fails_the_run_and_its_test_is_named(tmp_path):
    code, out = go(tmp_path, {"test_a.py": "import os\ndef test_ok():\n    pass\ndef test_dies():\n    os._exit(0)\n"})
    assert code == 1 and "no outcome: test_a.py::test_dies" in out and "PASSED" not in out, out


def test_no_tests_or_a_file_that_does_not_import_is_not_a_pass(tmp_path):
    assert go(tmp_path, {"test_a.py": "import nothing_like_this\n"})[0] == 1
    assert P.problems([{"collected": [], "done": {}}], [5])
    assert P.problems([{"collected": ["a"], "done": {"a": {"outcome": "passed"}}}, {"collected": ["a", "b"], "done": {}}], [0, 0])


def test_the_slowest_goes_first_and_a_test_without_a_time_counts_as_slow():
    items = [("a", None, 1), ("b", None, 2), ("c", "g", 3), ("d", "g", 4), ("new", None, 5)]
    assert [k for k, _ in P.units(items, {"a": 1, "b": 30, "c": 20, "d": 25})] == ["new", "together:g", "b", "a"]


def test_the_workers_reports_become_one_that_names_a_different_build():
    def report(test, outcome, mode="not run", version="v1"):
        return {"exe": "x", "version": version, "exit": 0, "tests": [{"test": test, "outcome": outcome}],
                "passed": 0, "failed": 0, "skipped": 0, "llm": {"mode": mode, "tries": [test] if mode != "not run" else []}}
    one = P.merged([report("b", "passed"), report("a", "failed", "fake")], 1)
    assert [t["test"] for t in one["tests"]] == ["a", "b"] and (one["passed"], one["failed"]) == (1, 1)
    assert one["llm"] == {"mode": "fake", "tries": ["a"]} and one["version"] == "v1" and json.dumps(one)
    assert P.merged([report("a", "passed"), report("b", "passed", version="v2")], 0)["version"] is None
