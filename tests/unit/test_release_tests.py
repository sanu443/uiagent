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
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
class Fake {
    static int Main(string[] a) {
        if (Environment.GetEnvironmentVariable("FAKE_NEEDS_INTERNAL") == "1" &&
            !File.Exists(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "_internal", "needed.txt"))) {
            Console.Error.WriteLine("fake uiagent: no _internal folder beside me"); return 3;
        }
        if (a.Length == 1 && a[0] == "--version") { Console.WriteLine("uiagent 1a2b3c4 A fake build (exe, built 2026-12-16 10:00 UTC)"); return 0; }
        if (a.Length == 1 && a[0] == "windows") { Console.Write(Environment.GetEnvironmentVariable("FAKE_USER_WINDOWS") ?? ""); return 0; }
        if (a.Length >= 1 && (a[0] == "windows" || a[0] == "background")) return 0;
        if (a.Length >= 2 && a[0] == "engine" && a[1] == "start") return StartEngine();
        if (a.Length >= 2 && a[0] == "engine" && a[1] == "serve") return Serve(a[2]);
        Console.Error.WriteLine("fake uiagent: not here: " + string.Join(" ", a));
        return 1;
    }

    // `engine start --background --json`: a fake engine (this exe, `engine serve`) that answers a few routes.
    static int StartEngine() {
        string info = Path.Combine(Path.GetTempPath(), "fake-engine-" + Guid.NewGuid().ToString("N") + ".json");
        var psi = new ProcessStartInfo(Process.GetCurrentProcess().MainModule.FileName, "engine serve \"" + info + "\"");
        psi.UseShellExecute = true; psi.WindowStyle = ProcessWindowStyle.Hidden;   // inherits no pipe of ours
        Process.Start(psi);
        for (int i = 0; i < 100 && !File.Exists(info); i++) System.Threading.Thread.Sleep(100);
        if (!File.Exists(info)) { Console.Error.WriteLine("fake engine did not start"); return 1; }
        System.Threading.Thread.Sleep(100);
        Console.WriteLine(File.ReadAllText(info));
        File.Delete(info);
        return 0;
    }

    static void Log(string line) {
        string f = Environment.GetEnvironmentVariable("FAKE_ENGINE_LOG");
        if (f != null) File.AppendAllText(f, line + "\n");
    }

    static int Serve(string info) {
        var l = new TcpListener(IPAddress.Loopback, 0);
        l.Start();
        int port = ((IPEndPoint)l.LocalEndpoint).Port;
        string url = "http://127.0.0.1:" + port;
        string desk = Environment.GetEnvironmentVariable("UIAGENT_DESKTOP") ?? "";
        string me = "{\"url\": \"" + url + "\", \"pid\": " + Process.GetCurrentProcess().Id + ", \"desktop\": \"" + desk +
                    "\", \"started_by\": \"command\", \"api\": 1}";
        File.WriteAllText(info + ".tmp", me); File.Move(info + ".tmp", info);
        while (true) {
            using (var c = l.AcceptTcpClient()) {
                var s = c.GetStream();
                var head = new StringBuilder();
                while (!head.ToString().EndsWith("\r\n\r\n")) { int b = s.ReadByte(); if (b < 0) break; head.Append((char)b); }
                string[] lines = head.ToString().Split(new[] { "\r\n" }, StringSplitOptions.None);
                string[] first = lines[0].Split(' ');
                string method = first[0], path = first.Length > 1 ? first[1] : "";
                int length = 0; bool studio = false;
                foreach (var h in lines) {
                    if (h.StartsWith("Content-Length:", StringComparison.OrdinalIgnoreCase)) length = int.Parse(h.Substring(15).Trim());
                    if (h.StartsWith("X-Studio:", StringComparison.OrdinalIgnoreCase) && h.Substring(9).Trim() == "1") studio = true;
                }
                var body = new byte[length]; int got = 0;
                while (got < length) { int n = s.Read(body, got, length - got); if (n <= 0) break; got += n; }
                Log(method + " " + path + " x-studio=" + (studio ? "1" : "0") + " " + Encoding.UTF8.GetString(body));
                int status = 200; string answer;
                bool stop = false;
                if (method != "GET" && !studio) { status = 403; answer = "{\"error\": \"X-Studio missing\"}"; }
                else if (method == "GET" && path == "/api/engine") answer = me;
                else if (method == "POST" && path == "/api/apps") answer = "{\"id\": \"fake\"}";
                else if (method == "POST" && path.StartsWith("/api/apps/") && path.EndsWith("/explore-first")) answer = "{\"answer\": \"no\"}";
                else if (method == "POST" && path == "/api/engine/stop") { answer = "{\"stopped\": true}"; stop = true; }
                else { status = 404; answer = "{\"error\": \"fake engine: not here\"}"; }
                byte[] o = Encoding.UTF8.GetBytes(answer);
                string h0 = "HTTP/1.1 " + status + " X\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: " + o.Length +
                            "\r\nConnection: close\r\n\r\n";
                byte[] hb = Encoding.ASCII.GetBytes(h0);
                s.Write(hb, 0, hb.Length); s.Write(o, 0, o.Length); s.Flush();
                if (stop) { c.Close(); return 0; }
            }
        }
    }
}
"""


pytestmark = pytest.mark.together("release-tests")      # one build of the fakes for the file


@pytest.fixture(scope="module")
def fake_exe(tmp_path_factory):
    """A uiagent.exe that only knows --version, `windows` and `background`: enough for a run in which no app is tested."""
    if not CSC.exists():
        pytest.skip("csc.exe of .NET Framework 4 is not on this PC")
    d = tmp_path_factory.mktemp("fake")
    (d / "fake.cs").write_text(FAKE, encoding="utf-8")
    subprocess.run([str(CSC), "/nologo", f"/out:{d / 'uiagent.exe'}", str(d / "fake.cs")], check=True, capture_output=True)
    return d / "uiagent.exe"


_COPY = {}


@pytest.fixture(scope="module", autouse=True)
def repo_untouched(tmp_path_factory):
    """Every run starts a copy of release-tests\\ (as unpacked from the zip), and the repo's own folder must be as before."""
    def state():
        return {p.name: p.read_bytes() for p in RUNNER.parent.iterdir()}
    before = state()
    copy = tmp_path_factory.mktemp("zip") / "uiagent-tests"
    shutil.copytree(RUNNER.parent, copy)
    _COPY["runner"] = copy / RUNNER.name
    yield
    _COPY.clear()
    assert state() == before, "running the release tests changed release-tests\\ in the repo"


def run(shell, *args, cwd=None, timeout=300, env=None):
    return subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(_COPY["runner"]), *args],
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


def test_a_run_starts_a_copy_of_the_runner_outside_the_repo(tmp_path):
    # An antivirus that judges a run suspicious (Bitdefender ATC did: an unsigned fake exe started from a Bypass script)
    # deletes the script it started and then blocks its path. Started from a copy, the repo's file is never the one at risk.
    r = run(SHELLS[0], "-Exe", str(tmp_path / "nothing.exe"), "-Out", str(tmp_path / "out"))
    started = Path(r.args[r.args.index("-File") + 1])
    assert ROOT not in started.parents, started
    assert started.read_bytes() == RUNNER.read_bytes()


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


def test_an_app_to_test_starts_the_engine_from_the_copy_registers_the_app_and_stops_it(fake_exe, tmp_path):
    # The tests drive uiagent through the engine's API (AGENT_MANUAL.md, THE ENGINE / THE CONTRACT): `engine start
    # --background --json` once an app is to be tested, every change with `X-Studio: 1`, the engine stopped at the end.
    # The fake engine knows no session, so the app's own tests fail; the engine's part must still hold.
    out, log = tmp_path / "results", tmp_path / "engine.log"
    app = tmp_path / "npp" / "notepad++.exe"
    app.parent.mkdir()
    shutil.copy2(fake_exe, app)
    r = run(SHELLS[0], "-Exe", str(fake_exe), "-App", "notepad++", "-NotepadPlusPlus", str(app), "-Out", str(out),
            env={"FAKE_ENGINE_LOG": str(log)})
    assert r.returncode == 1, r.stdout + r.stderr
    rep = json.loads((out / "report.json").read_text(encoding="utf-8-sig"))
    by_id = {t["id"]: t for t in rep["tests"]}
    assert by_id["engine"]["result"] == "passed", by_id["engine"]
    assert by_id["no-leftovers"]["result"] == "passed", by_id["no-leftovers"]
    commands = (out / "logs" / "commands.txt").read_text(encoding="utf-8-sig")
    assert "> uiagent.exe engine start --background --json" in commands
    requests = log.read_text(encoding="utf-8").splitlines()
    assert requests[0].startswith("GET /api/engine "), requests
    registered = [x for x in requests if x.startswith("POST /api/apps ")]
    assert registered and "x-studio=1" in registered[0] and '"notepad-plus-plus"' in registered[0], requests
    assert requests[-1].startswith("POST /api/engine/stop x-studio=1"), requests
