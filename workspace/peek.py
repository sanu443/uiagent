"""Print a window's UI Automation tree, for exploring an app before writing a Script.

    py peek.py "Settings"                      # the first visible window whose title matches the regex
    py peek.py "Settings" --open ms-settings:display --interactive
    py peek.py "Settings" --find "Display resolution"

--open opens a URI or command first (and waits for the window); --interactive keeps only controls that act;
--find lists matching controls (name, label or AutomationId contains the text) with what `read` returns.
The backend is chosen as in uiwork.py (UIAGENT_BACKEND=pywinauto|bridge to force one).
"""
import argparse
import sys

import uiwork as W


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("window", help="regex on the window title")
    ap.add_argument("--open", default="", help="URI or command to open first")
    ap.add_argument("--interactive", action="store_true")
    ap.add_argument("--find", default="")
    ap.add_argument("--max", type=int, default=800)
    a = ap.parse_args()
    if a.open:
        hwnd = W.open_app({"window": a.window, "exe": a.open}, target=a.open)
    else:
        found = W.windows(a.window)
        if not found:
            print(f"no visible window matches {a.window!r}. Windows: {[t for _, _, t in W.windows()][:30]}")
            return 2
        hwnd = found[0][0]
    with W.Window(hwnd) as win:
        print(f"# hwnd {hwnd}, pid {win.pid}, backend {win.kind}")
        if a.find:
            needle = a.find.lower()
            for n in W.walk(win.tree()):
                if needle in f"{n.name} {n.label} {n.aid}".lower():
                    print(f"{n.role} name={n.name!r} aid={n.aid!r} label={n.label!r} -> read={win.read(n)!r}")
        else:
            print(win.outline(interactive_only=a.interactive, max_nodes=a.max))
    return 0


if __name__ == "__main__":
    sys.exit(main())
