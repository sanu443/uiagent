"""Samples the user's desktop every 50 ms: owner of the foreground window, cursor moves with and without input.
Every second: windows of the test apps on any desktop. Ends when the file `sampler.stop` appears."""
import ctypes, json, sys, time
from ctypes import wintypes
from pathlib import Path
sys.path.insert(0, r"C:\Users\Administrator\Desktop\home-repo\.worktrees\uiagent\t09")
from uiagent import background as B
here = Path(__file__).parent; out = open(here / "sampler.jsonl", "a", encoding="utf-8", buffering=1)
def log(kind, **k): out.write(json.dumps({"t": time.strftime("%H:%M:%S"), "kind": kind, **k}) + "\n")
u = ctypes.WinDLL("user32")
class LI(ctypes.Structure): _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]
def inp():
    x = LI(ctypes.sizeof(LI)); u.GetLastInputInfo(ctypes.byref(x)); return x.tick
def cur():
    p = wintypes.POINT(); ok = u.GetCursorPos(ctypes.byref(p)); return (p.x, p.y) if ok else None
APPS = ("notepad++.exe", "eclipse.exe", "gup.exe")
pid = wintypes.DWORD(); tick, at = inp(), cur(); fg = None; seen = None; n = moves = foreign = none = blind = 0; locked = None
maxgap = 0; last = time.monotonic(); beat = look = 0
log("start", desktop=B.here(), cursor=at)
while not (here / "sampler.stop").exists():
    time.sleep(0.05); now = time.monotonic(); maxgap = max(maxgap, now - last); last = now; n += 1
    h = u.GetForegroundWindow(); pid.value = 0
    if h: u.GetWindowThreadProcessId(h, ctypes.byref(pid))
    else: none += 1
    p = B._process_name(pid.value).lower() if h else None
    if p != fg: log("foreground", process=p); fg = p
    b, c = inp(), cur()
    if c is None: blind += 1          # locked session: Windows tells neither cursor nor foreground window
    if (c is None) != locked: locked = c is None; log("blind" if locked else "sees", samples=n)
    if c != at and None not in (c, at):
        moves += 1
        if inp() == tick: foreign += 1; log("cursor-without-input", a=at, b=c)
    tick, at = b, c
    if now - look > 1:
        look = now
        w = sorted({(x["process"].lower(), x["desktop"]) for x in B.windows() if x["process"].lower() in APPS})
        if w != seen: log("app-windows", windows=w); seen = w
    if now - beat > 60:
        beat = now; log("beat", samples=n, no_foreground=none, blind=blind, cursor_moves=moves, foreign=foreign, max_gap=round(maxgap, 2), cursor=c)
log("stop", samples=n, no_foreground=none, blind=blind, cursor_moves=moves, foreign=foreign, max_gap=round(maxgap, 2))
