"""Where the time of a Script goes, step by step: the numbers of docs/limitations.md ("Speed and turns") and ADR 0006.

    py -3 tests/integration/measure_script.py [--repeat 5] [--runs] [--json FILE]

Not a pytest test (no `test_` prefix): a measuring harness, run by hand before and after a change to the Script runtime
or to the reads. It runs itself again on a hidden desktop of its own (`uiagent-measure-script`, or `UIAGENT_DESKTOP`),
starts a Notepad++ there with settings of its own in a temporary folder, and runs the Script "Create hello.txt" (File >
New, type, File > Save As..., the file name, Save, wait, check) `--repeat` times on it.

Per step, the median seconds spent in: `reads` (of the UIA tree), `menu` (looking for the main window's menu),
`actions` (sent to the app), `sleeps` (pauses and polls; the window list looked at while one waits is in it) and the
rest. A run counts only when every step passed and the file holds the text. `--runs` prints each run's total too.
Notepad++ is ended by pid.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from uiagent import background as B  # noqa: E402

DESKTOP = os.environ.get("UIAGENT_DESKTOP") or "uiagent-measure-script"
NOTEPAD_PP = Path(r"C:\Program Files\Notepad++\notepad++.exe")
KINDS = {"reads": ("snapshot", "snapshot_scope"), "menu": ("menu_items", "has_menu"),
         "actions": ("invoke_menu", "context_menu", "act"), "sleeps": ("sleep",)}


def hello(file: Path) -> dict:
    """The user's draft "Create hello.txt" with selectors that match (.scratch/wait-for-the-app/speed.md)."""
    return {"title": "Create hello.txt", "steps": [
        {"do": "menu", "value": "File > New"},
        {"do": "type", "target": 'pane[class="Scintilla"]:visible:nth(0)', "value": "Hello world"},
        {"do": "menu", "value": "File > Save As..."},
        {"do": "wait", "target": 'window "Save As"'},
        {"do": "type", "target": 'window "Save As" >> edit "File name:"', "value": str(file)},
        {"do": "click", "target": 'window "Save As" >> button "Save"', "danger": "writes the file"},
        {"do": "wait", "target": 'window "Save As"', "state": "gone"}],
        "postcondition": [{"target": f'window[name*="{file.name}"]', "state": "exists"}]}


class Clock:
    """Adds up the time spent in a Backend's methods, by kind; a call made inside another one is part of that one."""

    def __init__(self, backend_class):
        self.spent, self.inside = {}, False
        for kind, names in KINDS.items():
            for name in names:
                if hasattr(backend_class, name):
                    setattr(backend_class, name, self.timed(kind, getattr(backend_class, name)))

    def timed(self, kind, fn):
        def call(*a, **kw):
            if self.inside:
                return fn(*a, **kw)
            self.inside, t = True, time.perf_counter()
            try:
                return fn(*a, **kw)
            finally:
                self.inside = False
                self.spent[kind] = self.spent.get(kind, 0.0) + time.perf_counter() - t
        return call

    def take(self) -> dict:
        out, self.spent = self.spent, {}
        return out


def run(pid: int, file: Path, clock: Clock) -> dict:
    from uiagent import script
    from uiagent.explore.backend import PywinautoBackend
    steps = []
    clock.take()
    t0 = time.perf_counter()
    for ev in script.run(hello(file), {}, PywinautoBackend(pid)):
        if ev["type"] == "step":
            if not ev["ok"]:
                raise RuntimeError(f"{ev['text']}: expected {ev['expected']}, found {ev['found']}")
            steps.append({"text": ev["text"].replace(str(file), file.name), "total": ev["seconds"], **clock.take()})
    total = time.perf_counter() - t0
    if file.read_text(encoding="utf-8") != "Hello world":
        raise RuntimeError(f"{file.name} holds {file.read_text(encoding='utf-8')!r}")
    return {"total": total, "steps": steps}


def measure(repeat: int, folder: Path) -> list:
    from uiagent import snapshot
    from uiagent.explore.backend import PywinautoBackend
    settings = folder / "settings"
    settings.mkdir(parents=True)
    proc = subprocess.Popen([str(NOTEPAD_PP), "-multiInst", "-nosession", f"-settingsDir={settings}"], cwd=str(folder))
    try:
        end = time.monotonic() + 30
        while not any("Notepad++" in w.name + w.title for w in snapshot.top_windows(proc.pid)):
            if time.monotonic() > end:
                raise RuntimeError("Notepad++ showed no window")
            time.sleep(0.2)
        time.sleep(2)                                   # let it finish building its window
        clock = Clock(PywinautoBackend)
        return [run(proc.pid, folder / f"hello{i}.txt", clock) for i in range(repeat)]
    finally:
        subprocess.run(["taskkill", "/pid", str(proc.pid), "/t", "/f"], capture_output=True)


def table(runs: list) -> str:
    rows = [f"{'step':<42}{'total':>8}" + "".join(f"{k:>9}" for k in KINDS) + f"{'rest':>9}"]

    def row(text, parts):
        cells = [statistics.median(p.get(k, 0.0) for p in parts) for k in ("total", *KINDS)]
        rest = statistics.median(p["total"] - sum(p.get(k, 0.0) for k in KINDS) for p in parts)
        rows.append(f"{text[:40]:<42}{cells[0]:>8.2f}" + "".join(f"{c:>9.2f}" for c in [*cells[1:], rest]))
    for i, s in enumerate(runs[0]["steps"]):
        row(s["text"].replace("hello0", "hello"), [r["steps"][i] for r in runs])
    row("the whole run", [{"total": r["total"], **{k: sum(s.get(k, 0.0) for s in r["steps"]) for k in KINDS}} for r in runs])
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--runs", action="store_true", help="print each run's total too")
    ap.add_argument("--json", help="also write the raw seconds here")
    a = ap.parse_args(argv)
    if B.name() != DESKTOP or not B.hidden():
        os.environ["UIAGENT_DESKTOP"] = DESKTOP
        return B.run(["run-py", __file__, *(argv if argv is not None else sys.argv[1:])], desktop=DESKTOP)
    folder = Path(tempfile.mkdtemp(prefix="uiagent-measure-"))
    try:
        runs = measure(a.repeat, folder)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(table(runs), flush=True)
    if a.runs:
        print("runs: " + "  ".join(f"{r['total']:.2f}" for r in runs), flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(runs, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
