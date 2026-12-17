"""Time every read, menu walk, action and sleep of the hello.txt Script on an own Notepad++ on a hidden desktop."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
ROOT = Path(os.environ["PROF_ROOT"]); sys.path.insert(0, str(ROOT))
from uiagent import background as B
OUT = Path(os.environ["PROF_OUT"]); N = int(os.environ.get("PROF_N", "3"))
DESK = "uiagent-profile"
if B.name() != DESK or not B.hidden():
    os.environ["UIAGENT_DESKTOP"] = DESK
    raise SystemExit(B.run(["run-py", __file__], desktop=DESK))
from uiagent import script, snapshot
from uiagent.explore.backend import PywinautoBackend
import importlib; practice = importlib.import_module("uiagent.explore.practice")
log = []; depth = [0]
def wrap(owner, name, label=None):
    f = getattr(owner, name)
    def g(*a, **k):
        t = time.perf_counter(); depth[0] += 1
        try: r = f(*a, **k); return r
        finally:
            depth[0] -= 1
            extra = ""
            if name in ("snapshot", "snapshot_scope"):
                try: extra = sum(1 for _ in r.walk()) if r is not None else None
                except Exception: extra = "?"
            elif name == "act": extra = a[2] if len(a) > 2 else ""
            elif name == "sleep": extra = a[-1]
            log.append(("  " * depth[0] + (label or name), round(time.perf_counter() - t, 3), extra))
    setattr(owner, name, g)
for n in ("snapshot", "snapshot_scope", "menu_items", "invoke_menu", "act", "sleep"): wrap(PywinautoBackend, n)
for n in ("fingerprint", "report"): wrap(practice, n)
work = OUT.parent / "npp-prof"; shutil.rmtree(work, ignore_errors=True); (work / "set").mkdir(parents=True)
p = subprocess.Popen([r"C:\Program Files\Notepad++\notepad++.exe", "-multiInst", "-nosession", f"-settingsDir={work/'set'}"], cwd=str(work))
res = []
try:
    time.sleep(3)
    pid = next(w.pid for w in snapshot.top_windows() if "Notepad++" in (w.name + w.title) and w.pid == p.pid)
    for i in range(N):
        f = work / f"hello{i}.txt"
        S = {"title": "h", "steps": [{"do": "menu", "value": "File > New"},
          {"do": "type", "target": 'pane[class="Scintilla"]:visible:nth(0)', "value": "Hello world"},
          {"do": "menu", "value": "File > Save As..."}, {"do": "wait", "target": 'window "Save As"'},
          {"do": "type", "target": 'window "Save As" >> edit "File name:"', "value": str(f)},
          {"do": "click", "target": 'window "Save As" >> button "Save"', "danger": "x"},
          {"do": "wait", "target": 'window "Save As"', "state": "gone"}],
          "postcondition": [{"target": f'window[name*="hello{i}.txt"]', "state": "exists"}]}
        t0 = time.perf_counter(); rows = []
        for ev in script.run(S, {}, PywinautoBackend(pid)):
            if ev["type"] == "step":
                rows.append({"text": ev["text"], "ok": ev["ok"], "s": ev.get("seconds"), "found": ev.get("found"), "log": log[:]})
            log.clear()
        res.append({"total": time.perf_counter() - t0, "file": f.read_text() if f.exists() else None, "steps": rows})
finally:
    subprocess.run(["taskkill", "/pid", str(p.pid), "/t", "/f"], capture_output=True)
    OUT.write_text(json.dumps(res, indent=1), encoding="utf-8")
