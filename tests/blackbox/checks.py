"""What the Witness must have seen when a Script ran, per app, and the files it must have left: the judges of a Script
run, whoever made the Script (test_scripts.py's own, and an LLM's in the LLM group). A check never trusts the Script's
own "passed". Guide: docs/blackbox-tests.md ("Witness checks"). Never imports uiagent."""
import hashlib
import os
import time
from pathlib import Path

from .box import find, walk


def in_order(w, stages, seconds=60) -> list:
    """Wait for each `(say, check)` of `stages` in this order, each in a tree line after the one before; returns their
    line indexes. A stage that never comes fails with what was seen up to then and the last tree's windows."""
    at, after = [], -1
    for say, check in stages:
        try:
            after = w.until(check, seconds=seconds, after=after)
        except AssertionError as e:
            seen = "; then ".join(f"{s} (line {i})" for (s, _), i in zip(stages, at)) or "none of them"
            last = w.trees()[-1]["windows"] if w.trees() else []
            raise AssertionError(f"the witness never saw: {say}. Seen in order: {seen}. Windows in the last tree: "
                                 f"{[x['name'] for x in last]}. ({e})") from None
        at.append(after)
    return at


# -- Notepad++ ------------------------------------------------------------------------------------------------------

def npp_tabs(line) -> list:
    """The names of Notepad++'s tabs, in order."""
    return [e["name"] for e in find(line, role="tabitem")]


def npp_texts(line) -> list:
    """The text of each Scintilla editor pane (its name is its text)."""
    return [e["name"] for e in walk(line["windows"]) if e["class"] == "Scintilla"]


def npp_window(line) -> str:
    """The title of Notepad++'s main window ('*new 2 - Notepad++' once that tab holds unsaved text)."""
    return next((e["name"] for e in line["windows"] if e["name"].endswith("Notepad++")), "")


def npp_new_tab_with_text(w, text, tabs_before=("new 1",), seconds=60) -> list:
    """`text` typed into a new tab and nowhere else: one tab more than `tabs_before`, the new one is the tab shown, it has
    unsaved text and holds exactly `text` (a part typed elsewhere would be missing here), and no tree showed `text` in
    another tab. The moment before the first letter is not asked for: it can be shorter than a read. Returns the line index."""
    new = f"new {len(tabs_before) + 1}"
    at = in_order(w, [(f"a new tab {new!r} with the text {text!r}",
                       lambda x: npp_tabs(x) == [*tabs_before, new] and npp_window(x) == f"*{new} - Notepad++"
                       and text in npp_texts(x))], seconds)
    elsewhere = {npp_window(x) for x in w.trees() if text in npp_texts(x)} - {f"{new} - Notepad++", f"*{new} - Notepad++"}
    assert not elsewhere, f"the text {text!r} was shown in another tab too: {elsewhere}"
    return at


# -- Eclipse --------------------------------------------------------------------------------------------------------

def eclipse_workbench(line, workspace: Path) -> bool:
    """The workbench window on this workspace: Eclipse starts its window title with the workspace folder's name (the
    title, not the UIA name, which is 'Eclipse SDK')."""
    return any((e.get("title") or "").startswith(f"{Path(workspace).name} - ")
               and any(c["role"] == "menubar" for c in walk([e])) for e in line["windows"])


def eclipse_wizard(line, title="New Project") -> bool:
    """A window with that title anywhere in the tree (the wizard is sometimes under the workbench, sometimes top level)."""
    return bool(find(line, role="window", name=title))


def eclipse_project_shown(line, name) -> bool:
    """The project in a tree (the Project Explorer) and the New Project wizard closed."""
    return bool(find(line, role="treeitem", name=name)) and not eclipse_wizard(line)


def eclipse_new_project(w, workspace: Path, name: str, seconds=60) -> list:
    """The workbench on `workspace`, then the New Project wizard, then the project `name` shown with the wizard gone."""
    return in_order(w, [
        (f"the workbench on the workspace {Path(workspace).name!r}", lambda x: eclipse_workbench(x, workspace)),
        ("the window 'New Project'", eclipse_wizard),
        (f"the project {name!r} in the Project Explorer, the wizard closed", lambda x: eclipse_project_shown(x, name))],
        seconds)


def eclipse_state(line) -> dict:
    """What the next run finds: the windows (a dialog left open is one more) and the open tabs, views and editors."""
    return {"windows": sorted(e["name"] for e in walk(line["windows"]) if e["role"] == "window"),
            "tabs": sorted(e["name"] for e in find(line, role="tabitem"))}


def settled(box, state, seconds=30, **app) -> dict:
    """`state(tree)` of an app of the Box (`process` or `pid`), once two reads half a second apart agree."""
    end, last = time.monotonic() + seconds, None
    while True:
        now = state(box.api.post("/api/read/tree", {**app, "background": True})["result"])
        if now == last:
            return now
        assert time.monotonic() < end, f"the UI does not come to rest: {last} / {now}"
        last = now
        time.sleep(0.5)


def eclipse_project_on_disk(workspace: Path, name: str):
    """The project's folder in the workspace, with a .project file naming it."""
    f = Path(workspace) / name / ".project"
    assert f.is_file(), f"no {f}"
    assert f"<name>{name}</name>" in f.read_text(encoding="utf-8"), f"{f} does not name {name!r}"


# -- the user's own files -------------------------------------------------------------------------------------------

def user_files() -> dict:
    """A fingerprint of the user's own Notepad++ settings and session and of their Eclipse workspaces (`~/eclipse-w*`):
    every file's size and time outside `.metadata`, and the projects registered in `.metadata`. Take it before and
    after: the two must be equal. (Eclipse's `.metadata` itself is left out: an Eclipse the user has open writes there.)"""
    out = {}
    npp = Path(os.environ["APPDATA"]) / "Notepad++"
    for f in (npp / "config.xml", npp / "session.xml"):
        if f.exists():
            out[str(f)] = hashlib.sha256(f.read_bytes()).hexdigest()
    for ws in Path.home().glob("eclipse-w*"):
        if not (ws / ".metadata").is_dir():
            continue
        for f in ws.rglob("*"):
            rel = f.relative_to(ws)
            if f.is_file() and rel.parts[0] != ".metadata":
                st = f.stat()
                out[str(f)] = (st.st_size, st.st_mtime_ns)
        projects = ws / ".metadata" / ".plugins" / "org.eclipse.core.resources" / ".projects"
        out[str(projects)] = sorted(p.name for p in projects.iterdir()) if projects.is_dir() else None
    return out
