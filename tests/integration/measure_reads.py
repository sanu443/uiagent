"""How long a step's reads take on real apps: the numbers of docs/limitations.md ("Speed and turns").

    py -3 tests/integration/measure_reads.py [--apps demo,npp,eclipse] [--repeat 3] [--items 5000] [--json FILE]

Not a pytest test (no `test_` prefix): a measuring harness, run by hand before and after a change to the read path.
It runs itself again on its own hidden desktop (`uiagent-measure`), starts each app there with settings of its own
(the WinForms demo with `--items` rows in its list, Notepad++ with a new settings folder, Eclipse on a new workspace),
and times through the public API only:

    read              one whole read of the app (snapshot.app_root), and its size in elements
    act               Session.act: click the menu bar's Help item by selector (no-input: the menu is listed, not opened)
    act-ref           click another control by its ref (Eclipse: focus its Welcome page, which no click leaves alone), after a snapshot (one with a runtime id of its own: menu bar items
                      of Win32 menus have none, so a ref to one is always looked up in a whole read)
    act/-ref nochg    the same with changes=False (when this uiagent has it)
    step+expect       a Script step: menu Help > About, expect the About window
    wait              a Script wait step for the About window's close button (it is there: one read)
    wait_for          Session.wait_for the same
    close+expect      a Script step: click that button, expect the About window gone

Each case runs --repeat times; the table shows the median and the fastest, in seconds. Started apps are ended by pid.
"""
from __future__ import annotations

import argparse
import inspect
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from uiagent import background as B  # noqa: E402

DESKTOP = "uiagent-measure"
NOTEPAD_PP = Path(r"C:\Program Files\Notepad++\notepad++.exe")
ECLIPSE = Path(r"C:\Users\Administrator\tools\eclipse\eclipse.exe")

APPS = {
    "demo": {"window": "^measure demo$", "help": 'menuitem "Help"', "ref": 'checkbox "Create tests"', "about": "Help > About...",
             "dialog": 'window "About demo"', "close": 'window "About demo" >> button "OK"'},
    "npp": {"window": r"Notepad\+\+$", "help": 'menuitem "?"', "ref": 'tabitem "new 1"', "about": "? > About Notepad++",
            # its About box is a pane inside the main window
            "dialog": 'button "OK"', "close": 'window "new 1 - Notepad++" >> button "OK"'},
    "eclipse": {"window": "Eclipse IDE", "help": 'menuitem "Help"', "ref": "document#RootWebArea", "ref_do": "focus", "about": "Help > About Eclipse IDE",
                "dialog": 'window "About Eclipse IDE"', "close": 'window "About Eclipse IDE" >> button "Close"'},
}


def start(app: str, folder: Path, items: int):
    if app == "demo":
        cmd = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(ROOT / "tests" / "fixtures" / "demo_app.ps1"), "-Title", "measure demo", "-Items", str(items)]
    elif app == "npp":
        settings = folder / "npp-settings"
        settings.mkdir(parents=True, exist_ok=True)
        cmd = [str(NOTEPAD_PP), "-multiInst", "-nosession", f"-settingsDir={settings}"]
    else:
        ws = folder / "eclipse-ws"
        ws.mkdir(parents=True, exist_ok=True)
        cmd = [str(ECLIPSE), "-data", str(ws), "-configuration", str(folder / "eclipse-config"), "-nosplash"]
    return subprocess.Popen(cmd)


def timed(fn, repeat: int) -> list:
    out = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t)
    return out


def step(backend, s: dict) -> None:
    from uiagent import script
    evs = list(script.run({"title": "measure", "steps": [s]}, {}, backend, timeout=20))
    bad = [e for e in evs if e["type"] == "step" and not e["ok"]]
    if bad:
        raise RuntimeError(f"step failed: {bad[0]['expected']} / {bad[0]['found']}")


def measure(app: str, repeat: int, items: int, folder: Path) -> dict:
    from uiagent import snapshot as S
    from uiagent.explore.backend import PywinautoBackend
    from uiagent.session import Session
    cfg = APPS[app]
    proc = start(app, folder, items)
    res: dict = {}
    try:
        s = Session(learn=False)
        s.attach(window=cfg["window"], timeout=240 if app == "eclipse" else 60)
        time.sleep(15 if app == "eclipse" else 3)       # let the app finish building its window
        pid = s.pid
        res["elements"] = sum(1 for _ in S.app_root(pid).walk()) - 1
        res["read"] = timed(lambda: S.app_root(pid), repeat)
        nochg = "changes" in inspect.signature(s.act).parameters
        res["act"] = timed(lambda: s.act("click", cfg["help"]), repeat)
        if nochg:
            res["act nochg"] = timed(lambda: s.act("click", cfg["help"], changes=False), repeat)
        s.snapshot()
        ref = s.resolve(cfg["ref"]).ref
        do = cfg.get("ref_do", "click")
        res["act-ref"] = timed(lambda: s.act(do, ref), repeat)
        if nochg:
            res["act-ref nochg"] = timed(lambda: s.act(do, ref, changes=False), repeat)
        b = PywinautoBackend(pid)
        target = cfg["close"]
        for k in ("step+expect", "wait", "wait_for", "close+expect"):
            res[k] = []
        for _ in range(repeat):
            res["step+expect"] += timed(lambda: step(b, {"do": "menu", "value": cfg["about"],
                                                         "expect": [{"target": cfg["dialog"]}]}), 1)
            res["wait"] += timed(lambda: step(b, {"do": "wait", "target": target}), 1)
            res["wait_for"] += timed(lambda: s.wait_for(target, timeout=20)["ok"] or _fail("wait_for"), 1)
            res["close+expect"] += timed(lambda: step(b, {"do": "click", "target": target,
                                                          "expect": [{"target": cfg["dialog"], "state": "gone"}]}), 1)
    finally:
        subprocess.run(["taskkill", "/pid", str(proc.pid), "/t", "/f"], capture_output=True)
    return res


def _fail(what):
    raise RuntimeError(f"{what} failed")


def table(results: dict) -> str:
    keys = ["read", "act", "act nochg", "act-ref", "act-ref nochg", "step+expect", "wait", "wait_for", "close+expect"]
    rows = [f"{'case':<15}" + "".join(f"{a + ' (' + str(r.get('elements', '?')) + ')':>24}" for a, r in results.items())]
    for k in keys:
        if not any(k in r for r in results.values()):
            continue
        cells = []
        for r in results.values():
            v = r.get(k)
            cells.append(f"{statistics.median(v):>10.2f} (min {min(v):.2f})" if v else f"{'-':>24}")
        rows.append(f"{k:<15}" + "".join(f"{c:>24}" for c in cells))
    return "\n".join(rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--apps", default="demo,npp,eclipse")
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--items", type=int, default=5000)
    ap.add_argument("--json", help="also write the raw seconds here")
    a = ap.parse_args(argv)
    if B.name() != DESKTOP or not B.hidden():
        import os
        os.environ["UIAGENT_DESKTOP"] = DESKTOP
        return B.run(["run-py", __file__, *(argv if argv is not None else sys.argv[1:])], desktop=DESKTOP)
    folder = ROOT / ".measure-runs" / time.strftime("%Y%m%d-%H%M%S")
    results = {}
    try:
        for app in a.apps.split(","):
            try:
                results[app] = measure(app, a.repeat, a.items, folder / app)
            except Exception as e:  # noqa: BLE001 - one app failing must not lose the others' numbers
                print(f"{app}: {type(e).__name__}: {e}", flush=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(table(results), flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
