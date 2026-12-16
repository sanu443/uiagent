"""Group "example": AGENT_MANUAL.md's WORKED EXAMPLE: NOTEPAD++ OVER HTTP runs as printed, in Windows PowerShell 5.1,
against the build: its blocks 2 to the end, after the manual's helper `api` (THE CONTRACT) set to this Box's engine
(block 1 starts the engine, which the Box has done). Only `$npp` and `$work` are set to this PC and this Box. The
example checks each answer itself (`Check` throws), so the test needs its exit code, the two files it wrote, and the
app and Script it left in the engine. The must-fail test: the same example with a selector broken in its Script stops
at the Test run."""
import re
import subprocess

from .box import NOTEPAD_PP, need
from .llm import api_ps1

SECTION = "WORKED EXAMPLE: NOTEPAD++ OVER HTTP"


def example(box, change=lambda code: code) -> tuple:
    """The example's code as this Box runs it -> (path of example.ps1, its work folder)."""
    manual = (box.dir / "AGENT_MANUAL.md").read_text(encoding="utf-8")
    assert f"\n## {SECTION}\n" in manual, f"the manual has no section {SECTION}"
    section = manual.split(f"\n## {SECTION}\n", 1)[1].split("\n## ", 1)[0]
    blocks = re.findall(r"```powershell\n(.*?)```", section, re.S)
    assert len(blocks) >= 8 and "engine start --background" in blocks[0], "block 1 starts the engine; then the steps"
    work = box.dir / "example"
    code = "\n".join(blocks[1:])
    code, n = re.subn(r'^\$npp *= "[^"]*"', lambda _: f'$npp  = "{NOTEPAD_PP}"', code, flags=re.M)
    code, m = re.subn(r'^\$work = "[^"]*"', lambda _: f'$work = "{work}"', code, flags=re.M)
    assert n == m == 1, "the example sets $npp and $work once each, at the margin"
    f = box.dir / "example.ps1"
    f.write_text("$ErrorActionPreference = 'Stop'\n. .\\api.ps1\n" + change(code), encoding="utf-8-sig")
    api_ps1(box)
    return f, work


def run(box, script) -> subprocess.CompletedProcess:
    box.api                                         # the engine: on the Box's hidden desktop, as block 1 starts it
    p = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)], cwd=box.dir,
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       env=box.env(), creationflags=subprocess.CREATE_NO_WINDOW)
    (box.dir / "example.log").write_text(f"exit {p.returncode}\n{p.stdout}\n{p.stderr}", encoding="utf-8")
    return p


def test_the_worked_example_runs_as_printed(box):
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    script, work = example(box)
    p = run(box, script)
    assert p.returncode == 0 and not p.stderr.strip(), p.stdout[-3000:] + p.stderr[-3000:]
    assert (work / "test.txt").read_text(encoding="utf-8") == "From the Test run"
    assert (work / "published.txt").read_text(encoding="utf-8") == "From the published run"
    api = box.api
    assert [a["id"] for a in api.get("/api/apps")["apps"]] == ["notepad"]
    app = api.get("/api/apps/notepad")
    assert app["explore_first"] == {"app_model": False, "answer": "no"} and "-multiInst" in app["profile"]["new_instance"]
    prof = api.get("/api/apps/notepad/profile")
    assert prof["profile"] == app["profile"] and prof["path"].endswith("profile.json")
    assert api.post("/api/apps/notepad/profile", {"profile": prof["profile"]})["profile"] == prof["profile"]
    runs = api.get("/api/apps/notepad/scripts/save-a-text-as-a-file/runs")["runs"]
    assert [(r["test"], r["ok"]) for r in runs] == [(False, True), (True, True)], runs
    assert box.background() == []                   # block 8 closed what it started


def test_the_example_stops_at_the_first_surprise(box):
    """Must fail: a Script whose Save button is misnamed fails its Test run, and the example stops there."""
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    script, work = example(box, lambda code: code.replace('button \\"Save\\"", "danger"', 'button \\"Sav\\"", "danger"'))
    assert 'button \\"Sav\\"' in script.read_text(encoding="utf-8-sig")
    p = run(box, script)
    assert p.returncode != 0 and "not as expected: the Test run passed" in p.stdout + p.stderr, p.stdout[-3000:]
    assert not (work / "test.txt").exists()
