"""Run by test_hello_draft.py on the hidden desktop (`uiagent run-py`): the user's draft "Create hello.txt" as it was
written, and the same file dialog cases, on Notepad++ with its own settings and a temporary Documents folder.
    hello_draft.py NOTEPAD++.EXE FOLDER OUT  -> a JSON list of {case, ok, seconds, steps: [[ok, seconds, found]], files}"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from uiagent import script as SC
from uiagent import snapshot as S
from uiagent.explore.backend import PywinautoBackend

exe, folder, out = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
DRAFT = json.loads((Path(__file__).parents[1] / "fixtures" / "scripts" / "create-hello-txt.json").read_text(encoding="utf-8"))
said = []


def play(case, script, files=None):
    """`script` on a new Notepad++, whose Documents folder holds `files`."""
    work = folder / f"{len(said)}"
    docs = work / "Documents"
    docs.mkdir(parents=True)
    (work / "settings").mkdir()
    for name, text in (files or {}).items():
        (docs / name).write_text(text, encoding="utf-8")
    os.environ["DOCUMENTS"] = str(docs)
    app = subprocess.Popen([exe, "-multiInst", "-nosession", f"-settingsDir={work / 'settings'}"], cwd=str(work))
    try:
        end = time.monotonic() + 30
        while not any("Notepad++" in w.name for w in S.top_windows(app.pid)) and time.monotonic() < end:
            time.sleep(0.2)
        time.sleep(1)                                         # its start: not part of the Script
        evs = list(SC.run(script, {}, PywinautoBackend(app.pid)))
    finally:
        subprocess.run(["taskkill", "/pid", str(app.pid), "/t", "/f"], capture_output=True)
        app.wait(10)
    said.append({"case": case, "ok": evs[-1]["ok"], "seconds": evs[-1]["seconds"],
                 "steps": [[e["ok"], e["seconds"], e.get("found")] for e in evs if e["type"] == "step"],
                 "files": {p.relative_to(work).as_posix(): p.read_text(encoding="utf-8") for p in work.rglob("*.txt")}})


try:
    for _ in range(5):
        play("draft", DRAFT)
    over = json.loads(json.dumps(DRAFT))
    over["steps"].insert(6, {"do": "click", "target": 'window "Confirm Save As" >> button "Yes"'})
    play("existing name", over, {"hello.txt": "old"})
    for control in ("edit", "combobox"):
        play(f"open, {control}", {"title": "Open", "steps": [
            {"do": "menu", "value": "File > Open..."},
            {"do": "set_value", "target": f'window "Open" >> {control}[label="File name:"]', "value": "${env.DOCUMENTS}\\other.txt"},
            {"do": "click", "target": 'window "Open" >> splitbutton "Open"'},
            {"do": "wait", "target": 'window "*other.txt - Notepad++*"'}]}, {"other.txt": "other"})
    play("a window behind a dialog", {"title": "Focus", "steps": [
        {"do": "menu", "value": "File > Save As..."}, {"do": "wait", "target": 'window "Save As" >> edit[label="File name"]'},
        {"do": "type", "target": 'window "*new* - Notepad++*"', "value": "lost", "timeout": 2}]})
finally:
    with open(out, "w", encoding="utf-8") as f:
        json.dump(said, f, indent=1)
