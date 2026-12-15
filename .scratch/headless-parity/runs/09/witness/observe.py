"""Read-only witness on the hidden desktop, separate from uiagent's Script runner: plain Win32, no UIA, no uiagent reads.
Every 60 ms: titles of the app's windows, and (Notepad++) the Scintilla text by WM_GETTEXT; logs each change."""
import ctypes, json, os, sys, time
from ctypes import wintypes
u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
proc, log, stop = os.environ["OBS_PROC"], os.environ["OBS_LOG"], os.environ["OBS_LOG"] + ".stop"
P = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
u.SendMessageTimeoutW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_void_p, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
k.OpenProcess.restype = wintypes.HANDLE
k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
k.CloseHandle.argtypes = [wintypes.HANDLE]
def exe(h):
    p = wintypes.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p)); x = k.OpenProcess(0x1000, False, p.value)
    if not x: return ""
    b, n = ctypes.create_unicode_buffer(600), wintypes.DWORD(600); k.QueryFullProcessImageNameW(x, 0, b, ctypes.byref(n)); k.CloseHandle(x)
    return os.path.basename(b.value).lower()
def cls(h): b = ctypes.create_unicode_buffer(200); u.GetClassNameW(h, b, 200); return b.value
def text(h):
    b = ctypes.create_unicode_buffer(4000); r = ctypes.c_size_t()
    return b.value if u.SendMessageTimeoutW(h, 0x000D, 4000, b, 2, 300, ctypes.byref(r)) else None
last = None
with open(log, "a", encoding="utf-8", buffering=1) as f:
    while not os.path.exists(stop):
        tops = []; u.EnumWindows(P(lambda h, _: tops.append(h) or True), 0)
        tops = [h for h in tops if u.IsWindowVisible(h) and exe(h) == proc]
        texts = []
        for t in tops:
            if cls(t) == "Notepad++":
                kids = []; u.EnumChildWindows(t, P(lambda h, _: kids.append(h) or True), 0)
                texts += [text(c) for c in kids if cls(c) == "Scintilla" and u.IsWindowVisible(c)]
        now = {"titles": sorted(filter(None, (text(t) for t in tops))), "texts": texts}
        if now != last: f.write(json.dumps({"t": time.strftime("%H:%M:%S"), **now}) + "\n"); last = now
        time.sleep(0.06)
