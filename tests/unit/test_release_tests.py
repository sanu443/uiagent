"""The release tests (release-tests/run-tests.ps1, packed by build-release-tests.ps1) as a process, on a fake uiagent.exe.

What the real apps need is checked by running the zip on this PC (docs/release-tests.md); these tests cover what must hold
on any PC: the zip's contents, that both PowerShells read the script, the exit codes, that a run with no app to test fails,
that a skipped app is reported as skipped, and that the report holds no user name or home path."""
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "release-tests" / "run-tests.ps1"
SHELLS = [s for s in ("powershell.exe", "pwsh.exe") if shutil.which(s)]
CSC = Path(os.environ.get("SystemRoot", r"C:\Windows")) / r"Microsoft.NET\Framework64\v4.0.30319\csc.exe"

FAKE = r"""
using System;
class Fake {
    static int Main(string[] a) {
        if (Environment.GetEnvironmentVariable("FAKE_NEEDS_INTERNAL") == "1" &&
            !System.IO.File.Exists(System.IO.Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "_internal", "needed.txt"))) {
            Console.Error.WriteLine("fake uiagent: no _internal folder beside me"); return 3;
        }
        if (a.Length == 1 && a[0] == "--version") { Console.WriteLine("uiagent 1a2b3c4 A fake build (exe, built 2026-12-16 10:00 UTC)"); return 0; }
        if (a.Length == 1 && a[0] == "windows") { Console.Write(Environment.GetEnvironmentVariable("FAKE_USER_WINDOWS") ?? ""); return 0; }
        if (a.Length >= 1 && (a[0] == "windows" || a[0] == "background")) return 0;
        Console.Error.WriteLine("fake uiagent: not here: " + string.Join(" ", a));
        return 1;
    }
}
"""


@pytest.fixture(scope="module")
def fake_exe(tmp_path_factory):
    """A uiagent.exe that only knows --version, `windows` and `background`: enough for a run in which no app is tested."""
    if not CSC.exists():
        pytest.skip("csc.exe of .NET Framework 4 is not on this PC")
    d = tmp_path_factory.mktemp("fake")
    (d / "fake.cs").write_text(FAKE, encoding="utf-8")
    subprocess.run([str(CSC), "/nologo", f"/out:{d / 'uiagent.exe'}", str(d / "fake.cs")], check=True, capture_output=True)
    return d / "uiagent.exe"


def run(shell, *args, cwd=None, timeout=300, env=None):
    return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(RUNNER), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=cwd,
                          env={**os.environ, **(env or {})})


def test_the_script_is_ascii_so_windows_powershell_reads_it_without_a_bom():
    RUNNER.read_bytes().decode("ascii")


@pytest.mark.parametrize("shell", SHELLS)
def test_both_powershells_parse_it(shell):
    code = (f"$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('{RUNNER}', [ref]$null, [ref]$e); "
            "if ($e) { $e | ForEach-Object { $_.Message }; exit 1 }")
    r = subprocess.run([shell, "-NoProfile", "-Command", code], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_the_zip_holds_one_folder_with_the_script_and_the_guide(tmp_path):
    out = tmp_path / "uiagent-tests.zip"
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                        str(ROOT / "build-release-tests.ps1"), "-Out", str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    names = sorted(n.replace("\\", "/") for n in zipfile.ZipFile(out).namelist() if not n.endswith(("/", "\\")))
    assert names == ["uiagent-tests/GUIDE.md", "uiagent-tests/run-tests.ps1"]


def test_without_an_exe_it_cannot_start_and_says_so(tmp_path):
    r = run(SHELLS[0], "-Exe", str(tmp_path / "nothing.exe"), "-Out", str(tmp_path / "out"))
    assert r.returncode == 2
    assert "uiagent.exe not found" in r.stdout


@pytest.mark.parametrize("shell", SHELLS)
def test_no_testable_app_fails_and_the_missing_app_is_skipped(shell, fake_exe, tmp_path):
    out = tmp_path / "results"
    r = run(shell, "-Exe", str(fake_exe), "-App", "eclipse", "-Eclipse", str(tmp_path / "no-eclipse.exe"), "-Out", str(out))
    assert r.returncode == 1, r.stdout + r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8-sig"))
    assert rep["result"] == "FAILED"
    assert rep["version"].startswith("uiagent 1a2b3c4 ")
    assert rep["apps"] == [{"app": "eclipse", "status": "skipped", "reason": rep["apps"][0]["reason"]}]
    assert "not found" in rep["apps"][0]["reason"]
    by_id = {t["id"]: t["result"] for t in rep["tests"]}
    assert by_id == {"version": "passed", "apps": "failed", "no-leftovers": "passed"}
    md = (out / "report.md").read_text(encoding="utf-8-sig")
    assert md.startswith("# uiagent release tests: FAILED")
    assert "| eclipse | skipped |" in md


def test_a_folder_build_is_tested_with_its_internal_folder(fake_exe, tmp_path):
    # The release is a folder build (docs/release.md): uiagent.exe runs only with its `_internal\` beside it.
    build = tmp_path / "build"
    (build / "_internal").mkdir(parents=True)
    (build / "_internal" / "needed.txt").write_text("x", encoding="ascii")
    shutil.copy2(fake_exe, build / "uiagent.exe")
    out = tmp_path / "results"
    r = run(SHELLS[0], "-Exe", str(build / "uiagent.exe"), "-App", "eclipse", "-Eclipse", str(tmp_path / "none.exe"),
            "-Out", str(out), env={"FAKE_NEEDS_INTERNAL": "1"})
    assert r.returncode == 1, r.stdout + r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8-sig"))
    assert {t["id"]: t["result"] for t in rep["tests"]}["version"] == "passed", rep


def test_the_report_holds_no_user_name_or_home_path(fake_exe, tmp_path):
    # The results folder under the user's home: its path must not reach the report either.
    out = tmp_path / "results"
    r = run(SHELLS[0], "-Exe", str(fake_exe), "-App", "notepad++", "-NotepadPlusPlus", str(tmp_path / "no-npp.exe"),
            "-Out", str(out))
    assert r.returncode == 1
    for name in ("report.md", "report.json"):
        text = (out / name).read_text(encoding="utf-8-sig")
        for private in (os.environ["USERPROFILE"], os.environ["USERPROFILE"].replace("\\", "\\\\"), str(out),
                        os.environ.get("COMPUTERNAME", "")):
            assert private.lower() not in text.lower(), (name, private)
        assert os.environ["USERNAME"].lower() not in text.lower()


def test_a_wrong_commit_fails_the_version_test(fake_exe, tmp_path):
    out = tmp_path / "results"
    r = run(SHELLS[0], "-Exe", str(fake_exe), "-App", "eclipse", "-Eclipse", str(tmp_path / "none.exe"), "-Out", str(out),
            "-Commit", "9f9f9f9")
    assert r.returncode == 1
    rep = json.loads((out / "report.json").read_text(encoding="utf-8-sig"))
    version = next(t for t in rep["tests"] if t["id"] == "version")
    assert version["result"] == "failed" and "9f9f9f9" in version["expected"]


def test_an_app_the_user_has_open_is_skipped_and_never_started(fake_exe, tmp_path):
    # `uiagent.exe windows` (the user's own desktop) lists Notepad++: the run must not start it, and must fail for want of an app.
    out = tmp_path / "results"
    r = run(SHELLS[0], "-Exe", str(fake_exe), "-App", "notepad++", "-NotepadPlusPlus", str(fake_exe), "-Out", str(out),
            env={"FAKE_USER_WINDOWS": "notepad++.exe          pid=4242   new 1 - Notepad++\r\n"})
    assert r.returncode == 1, r.stdout + r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8-sig"))
    assert rep["apps"][0]["status"] == "skipped" and "open" in rep["apps"][0]["reason"]
    commands = (out / "logs" / "commands.txt").read_text(encoding="utf-8-sig")
    assert "call ui_start" not in commands and "> uiagent.exe test " not in commands
