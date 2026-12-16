"""Group "exploration": "explore this app first?", an Exploration (a Survey, no LLM) of Notepad++ on the hidden desktop and
the App Model it leaves, App Model export and import, and what the commands that need an LLM say when there is none
(the Box hides every provider). As AGENT_MANUAL.md promises: EXPLORATION AND THE APP MODEL, WITHOUT CLAUDE OR COPILOT CLI,
COMMAND REFERENCE (`explore`, `model`). Exit codes: 0 done, 1 failed (also a cancelled job's `follow`), 2 a question."""
import difflib
import json
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .box import NOTEPAD_PP, find, need, walk

APP = "notepad"                     # the id `app add Notepad++` gives


def register(box, model=None) -> str:
    """Notepad++ as a Studio app of this Box (`app add`), with an App Model folder in the Box; returns the app's id."""
    out = box.run("app", "add", "Notepad++", "--exe", NOTEPAD_PP, "--window", r" - Notepad\+\+",
                  "--model-dir", model or box.dir / "model", "--json").json()
    return out["app"]["id"]


def test_without_an_app_model_starting_work_is_a_question_naming_both_flags(box):
    app = register(box)
    assert app == APP
    for command in (("chat", "new", app), ("author", "new", app), ("call", "ui_start", "--app", app, "--background")):
        asked = box.run(*command, ok=2)
        said = asked.out + asked.err
        assert "no App Model" in said and "--explore" in said and "--no-explore" in said, command
    assert "not answered yet" in box.run("explore", "first", app).out
    assert box.run("background", "list", "--json").json() == []          # the question came before anything started
    chat = box.run("chat", "new", app, "--no-explore", "--json").json()["chat"]["id"]
    assert "no, go on without" in box.run("explore", "first", app).out
    again = box.run("chat", "new", app, "--json").json()["chat"]["id"]   # remembered: no question any more
    assert again != chat
    assert {chat, again} <= {c["id"] for c in box.run("chat", "list", app, "--json").json()["chats"]}


def test_without_an_llm_provider_the_commands_that_need_one_say_what_is_missing(box):
    """The Box's PATH holds no `claude` or `copilot`, and its data folder no Copilot copy: there is no provider."""
    status = box.run("provider", "status").out
    assert "claude: not installed" in status and "copilot: not installed" in status
    app = register(box)
    missing = {"copilot": "Copilot CLI is not here. Get the copy that comes with uiagent: `uiagent provider install copilot`",
               "claude": "Claude Code is not installed"}
    for provider, what in missing.items():
        chat = box.run("chat", "new", app, "--no-explore", "--provider", provider, "--json").json()["chat"]["id"]
        said = box.run("chat", "say", app, chat, "Make a Script that opens a new tab", ok=1)
        assert what in said.out + said.err, said
    box.run("author", "new", app, "--provider", "claude")
    said = box.run("author", "say", "Make a Script that opens a new tab", ok=1)
    assert missing["claude"] in said.out + said.err, said
    # an Exploration's Describe phase needs the LLM: the plan becomes a Survey and says why; nothing runs without a yes
    job = box.run("explore", "plan", app, "--json").json()["job"]
    assert job["status"] == "awaiting_ok" and job["estimate"]["tokens"] == 0 and job["estimate"]["agent"] is False
    assert "Survey only" in job["estimate"]["text"] and "needs an LLM" in job["estimate"]["text"]
    assert box.run("background", "list", "--json").json() == []


def _settings(folder: Path) -> dict:
    """Every file of a Notepad++ settings folder, as text; config.xml as one line per setting, sorted, without what
    Notepad++ records about its own windows rather than settings: where a dialog was last shown (`...Position`) and an
    empty entry of the Find history (written when the Find dialog was opened and nothing was searched)."""
    files = {}
    for f in sorted(folder.rglob("*")):
        if not f.is_file():
            continue
        name = str(f.relative_to(folder))
        if f.name != "config.xml":
            files[name] = f.read_text(encoding="utf-8", errors="replace")
            continue
        lines, root = [], ET.parse(f).getroot()

        def add(e, path):
            here = f"{path}/{e.tag}"
            if e.tag == "GUIConfig" and e.get("name", "").endswith("Position"):
                return
            if path.endswith("/FindHistory") and set(e.attrib) == {"name"} and not e.get("name"):
                return
            lines.append(f"{here} {sorted(e.attrib.items())} {(e.text or '').strip()!r}")
            for c in e:
                add(c, here)
        add(root, "")
        files[name] = "\n".join(sorted(lines))
    return files


def _changes(before: dict, after: dict) -> list:
    """What differs between two `_settings`, as unified diff lines."""
    lines = []
    for name in sorted(set(before) | set(after)):
        lines += difflib.unified_diff(before.get(name, "").splitlines(), after.get(name, "").splitlines(), name, name,
                                      lineterm="", n=0)
    return lines


def _pages(box, app, env=None) -> dict:
    """Every page of the App Model as `model show` lists it, with its text from `model page`."""
    summary = box.run("model", "show", app, "--json", env=env).json()
    return {p["path"]: box.run("model", "page", app, p["path"], "--json", env=env).json()["text"] for p in summary["pages"]}


def _dialogs(line) -> set:
    """The names of the dialogs open in a tree line: windows inside Notepad++'s main window (that is where UIA puts the
    dialogs it owns), and any top-level window with a name other than the main window."""
    names = set()
    for top in line["windows"]:
        if top["name"].endswith(" - Notepad++"):
            names |= {e["name"] for e in walk(top["children"]) if e["role"] in ("window", "dialog")}
        else:
            names.add(top["name"])
    return {n for n in names if n}


def named(dialogs: set, pages: dict) -> set:
    """The dialogs of `dialogs` that the App Model has a Screen page for, whose text names it too."""
    return {d for d in dialogs for path, text in pages.items() if path.startswith("screens/") and d in text}


def test_a_survey_of_notepad_plus_plus_and_its_app_model(box):
    need(NOTEPAD_PP, "Notepad++", "UIAGENT_NOTEPADPP")
    # Notepad++ with a settings folder of its own, as the Survey will start it; its settings after one start and close
    settings = box.notepad_pp_app()
    npp = box.launch(f'"{NOTEPAD_PP}" -multiInst -nosession -settingsDir="{settings}"', r"Notepad\+\+$", "npp", "notepad++.exe")
    box.run("background", "close", npp.pid)
    before = _settings(settings)
    model = box.dir / "model"
    model.mkdir()
    (model / "profile.json").write_text(json.dumps({"new_instance": [
        "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"]}), encoding="utf-8")
    # the engine on the Box's hidden desktop: an engine on the user's desktop would attach to the user's own Notepad++
    assert "hidden desktop" in box.run("engine", "start", "--background").out
    app = register(box, model)
    playground = box.dir / "playground"            # with a playground, the Survey starts the app by profile.json
    playground.mkdir()
    box.run("project", "import", app, playground, "--playground")

    # the plan first: nothing runs until the yes
    planned = box.run("explore", "plan", app, "--mode", "survey", "--actions", 6, "--minutes", 3)
    assert "Survey" in planned.out and f"uiagent explore start {app} " in planned.out + planned.err
    job = box.run("explore", "list", app, "--json").json()["jobs"][0]
    assert job["status"] == "awaiting_ok" and box.run("background", "list", "--json").json() == []

    with box.witness("--process", "notepad++.exe", "--wait", 120, name="survey") as w:
        done = box.run("explore", "start", app, job["id"], "--follow", "--new-instance", "--json", timeout=600).json()["job"]
        assert done["status"] == "done" and done["report"]["actions"] >= 3 and done["report"]["states_found"] >= 3, done
        last = w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1"] and not _dialogs(x))
    summary = box.run("model", "show", app)
    shown = box.run("model", "show", app, "--json").json()
    assert shown["states"] == done["report"]["states_found"]
    pages = _pages(box, app)
    seen = set().union(*map(_dialogs, w.trees()))
    found = named(seen, pages)
    assert found, f"no dialog the witness saw ({sorted(seen)}) has a Screen page: {sorted(pages)}"
    assert any(d in summary.out for d in found)                    # the summary names it too
    assert any(d in pages["index.md"] or any(d in t for p, t in pages.items() if p.startswith("areas/")) for d in found)
    # no open document changed: one tab, not modified, empty
    assert find(w.lines[last], role="window", name="new 1 - Notepad++")

    # a running Exploration followed and cancelled from other commands
    jid = box.run("explore", "plan", app, "--mode", "survey", "--actions", 40, "--yes", "--new-instance", "--json").json()["job"]["id"]
    follower = box.popen("explore", "follow", app, jid, "--json")
    time.sleep(5)
    cancelled = box.run("explore", "cancel", app, jid)
    assert "stops after its current action" in cancelled.out or "ended" in cancelled.out
    out, err = follower.communicate(timeout=300)
    assert follower.returncode == 1, (out, err)
    job = json.loads(out)["job"]
    assert job["status"] == "cancelled" and job["report"]["actions"] < 40

    # export, and import into a clean data folder: the same pages, and it says what was added
    zip_file = box.dir / "npp-model.zip"
    pages = _pages(box, app)                         # the cancelled Survey added to them
    assert "app version 8." in box.run("model", "export", app, "--out", zip_file).out
    again = box.run("model", "export", app, "--out", zip_file, ok=2)
    assert "--overwrite" in again.out + again.err
    clean = box.env(UIAGENT_STUDIO_DIR=box.dir / "clean" / "studio", UIAGENT_MODEL_DIR=box.dir / "clean" / "models",
                    UIAGENT_DOCS_ROOT=box.dir / "clean" / "docs")
    try:
        assert box.run("app", "add", "Notepad++", "--exe", NOTEPAD_PP, "--json", env=clean).json()["app"]["id"] == app
        assert box.run("model", "show", app, "--json", env=clean).json()["states"] == 0
        imported = box.run("model", "import", app, zip_file, "--json", env=clean).json()
        assert imported["added"] > 0 and imported["upgraded"] == 0
        said = box.run("model", "import", app, zip_file, env=clean).out
        assert re.search(r"0 added, 0 upgraded, \d+ kept", said), said     # the same again adds nothing
        assert _pages(box, app, env=clean) == pages
    finally:
        box.run("engine", "stop", "--force", env=clean, ok=None)

    # the Surveys changed no setting
    box.run("background", "close")
    assert box.background() == []
    assert not _changes(before, _settings(settings)), "\n".join(_changes(before, _settings(settings)))


def test_the_app_model_check_can_say_no(box):
    """The group's test that must fail: an App Model with nothing in it names no dialog, and a page it lacks is exit 1."""
    app = register(box)
    assert "nothing known yet" in box.run("model", "show", app).out
    assert box.run("model", "show", app, "--json").json()["states"] == 0
    assert "screens/preferences.md" not in _pages(box, app)
    box.run("model", "page", app, "screens/preferences.md", ok=1)
    assert not named({"Preferences"}, _pages(box, app))
