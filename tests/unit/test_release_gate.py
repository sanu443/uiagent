"""The release gate (release-gate.ps1), which publish-release.ps1 runs on the two reports of the build it staged: the black-box
suite's `--report` JSON and the release tests' report.json. A release may be published only when both passed, no
required app was skipped, and no test outside the LLM group was skipped; it always says whether the LLM group ran on this
build. Guide: docs/release.md, "The gate"."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "release-gate.ps1"
VERSION = "uiagent 1a2b3c4 A build (exe, built 2026-12-16 10:00 UTC)"


def suite(*tests, llm="not run", tries=(), version=VERSION):
    tests = [{"test": f"tests/blackbox/test_{g}.py::{n}", "group": g, "outcome": o, "reason": r, "seconds": 1.0,
              "llm": g == "llm"} for g, n, o, r in tests]
    return {"exe": "x", "version": version, "exit": 0, "tests": tests,
            **{k: sum(t["outcome"] == k for t in tests) for k in ("passed", "failed", "skipped")},
            "llm": {"mode": llm, "tries": list(tries)}}


def release(result="PASSED", apps=(("notepad-plus-plus", "tested"), ("notepad", "tested"), ("eclipse", "tested")),
            version=VERSION):
    return {"result": result, "version": version, "apps": [{"app": a, "status": s, "reason": ""} for a, s in apps],
            "tests": [], "passed": 10, "failed": 0 if result == "PASSED" else 1}


GOOD = [("reading", "test_a", "passed", ""), ("studio", "test_b", "passed", "")]


def gate(tmp_path, s, r, *extra):
    (tmp_path / "suite.json").write_text(json.dumps(s), encoding="utf-8")
    (tmp_path / "report.json").write_text(json.dumps(r), encoding="utf-8-sig")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(GATE),
                        "-Suite", str(tmp_path / "suite.json"), "-ReleaseTests", str(tmp_path / "report.json"),
                        "-Version", VERSION, *extra], capture_output=True, text=True, timeout=120)
    return p.returncode, p.stdout + p.stderr


def test_both_passed_on_this_build_opens_the_gate_and_says_the_llm_group_did_not_run(tmp_path):
    code, out = gate(tmp_path, suite(*GOOD), release())
    assert code == 0, out
    assert "GATE: OPEN" in out
    assert "LLM group: not run on this build" in out


def test_a_failed_suite_test_closes_it_and_names_the_test(tmp_path):
    code, out = gate(tmp_path, suite(*GOOD, ("mcp", "test_c", "failed", "call: AssertionError: no tree")), release())
    assert code == 1 and "GATE: CLOSED" in out
    assert "test_mcp.py::test_c" in out and "no tree" in out


def test_a_skipped_suite_test_outside_the_llm_group_closes_it(tmp_path):
    code, out = gate(tmp_path, suite(*GOOD, ("studio", "test_npp", "skipped", "Notepad++ is not installed at X")), release())
    assert code == 1 and "GATE: CLOSED" in out and "Notepad++ is not installed" in out


def test_failed_release_tests_close_it(tmp_path):
    code, out = gate(tmp_path, suite(*GOOD), release("FAILED"))
    assert code == 1 and "release tests: FAILED" in out


def test_a_required_app_skipped_by_the_release_tests_closes_it_and_another_does_not(tmp_path):
    skipped_npp = release(apps=(("notepad-plus-plus", "skipped"), ("notepad", "tested"), ("eclipse", "tested")))
    code, out = gate(tmp_path, suite(*GOOD), skipped_npp)
    assert code == 1 and "notepad-plus-plus" in out and "skipped" in out
    skipped_pad = release(apps=(("notepad-plus-plus", "tested"), ("notepad", "skipped"), ("eclipse", "tested")))
    code, out = gate(tmp_path, suite(*GOOD), skipped_pad)
    assert code == 0, out
    code, out = gate(tmp_path, suite(*GOOD), skipped_pad, "-RequiredApps", "notepad-plus-plus,notepad,eclipse")
    assert code == 1


def test_reports_of_another_build_close_it(tmp_path):
    other = "uiagent 9f9f9f9 Older (exe, built 2026-12-15 10:00 UTC)"
    code, out = gate(tmp_path, suite(*GOOD, version=other), release())
    assert code == 1 and "9f9f9f9" in out
    code, out = gate(tmp_path, suite(*GOOD), release(version=other))
    assert code == 1


def test_a_missing_report_closes_it(tmp_path):
    (tmp_path / "report.json").write_text(json.dumps(release()), encoding="utf-8")
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(GATE),
                        "-Suite", str(tmp_path / "none.json"), "-ReleaseTests", str(tmp_path / "report.json"),
                        "-Version", VERSION], capture_output=True, text=True, timeout=120)
    assert p.returncode == 1 and "GATE: CLOSED" in p.stdout


def test_the_llm_groups_mode_and_tries_are_said(tmp_path):
    llm = [("llm", "test_fixed", "passed", "")]
    code, out = gate(tmp_path, suite(*GOOD, *llm, llm="fake"), release())
    assert code == 0 and "LLM group: on fakes (no LLM) on this build: 1 passed, 0 failed" in out
    tries = [{"test": "test_fixed", "try": 1, "passed": False, "reason": "x", "calls": {"user": 1, "provider turns": 3}},
             {"test": "test_fixed", "try": 2, "passed": True, "reason": None, "calls": {"user": 1, "provider turns": 2}}]
    code, out = gate(tmp_path, suite(*GOOD, *llm, llm="real", tries=tries), release())
    assert code == 0 and "LLM group: with a real LLM on this build: 1 passed, 0 failed; 7 real LLM calls" in out
    skipped = [("llm", "test_fixed", "skipped", "claude is not signed in here")]
    code, out = gate(tmp_path, suite(*GOOD, *skipped, llm="not run"), release())
    assert code == 0 and "LLM group: not run on this build" in out           # not asked for: a skip there is no failure
