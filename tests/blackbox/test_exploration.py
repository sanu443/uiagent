"""Group "exploration": "explore this app first?", an Exploration (a Survey, no LLM) of Notepad++ on the hidden desktop and
the App Model it leaves, App Model export and import, and what needs an LLM says when there is none (the Box hides every
provider). As AGENT_MANUAL.md promises: EXPLORATION AND THE APP MODEL, WITHOUT CLAUDE OR COPILOT CLI, API REFERENCE (the routes of
`explore`, `model`), all through the engine's API. The commands' side of the same (the question "explore it first?" as
exit 2 with both flags, the Author client without a provider): group "cli"."""
import difflib
import json
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from .box import NOTEPAD_PP, find, need, walk

APP = "notepad"                     # the id `app add Notepad++` gives


def register(box, model=None) -> str:
    """Notepad++ as a Studio app of this Box (`POST /api/apps`), with an App Model folder in the Box; returns its id."""
    return box.add_app("Notepad++", NOTEPAD_PP, window=r" - Notepad\+\+", model_dir=model or box.dir / "model")


def test_without_an_app_model_the_question_comes_before_any_work(box):
    """"Explore this app first?" is a standing question (`GET .../explore-first`); an agent's `ui_start` that answers yes
    gets the way to the plan and starts nothing (the Exploration starts the app itself), and the answer is remembered.
    (Never a `ui_start` without an answer here: it would start Notepad++ with the user's own settings.)"""
    api = box.api
    app = register(box)
    assert app == APP
    assert api.get(f"/api/apps/{app}/explore-first") == {"app_model": False, "answer": None}
    said = api.post("/api/sessions/s/start", {"args": {"app": app, "explore": True}, "background": True})
    assert said["ok"] and said["result"]["started"] is False, said
    assert "no App Model" in said["result"]["app_model"] and "explore" in said["result"]["app_model"], said
    assert box.background() == [] and api.get("/api/chats")["chats"] == []           # nothing started
    assert api.get(f"/api/apps/{app}/explore-first")["answer"] == "yes"               # remembered
    api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    assert api.get(f"/api/apps/{app}/explore-first")["answer"] == "no"
    chat = api.post(f"/api/apps/{app}/chats", {})["id"]
    again = api.post(f"/api/apps/{app}/chats", {})["id"]
    assert again != chat and {chat, again} <= {c["id"] for c in api.get(f"/api/apps/{app}/chats")["chats"]}


def test_without_an_llm_provider_what_needs_one_says_what_is_missing(box):
    """The Box's PATH holds no `claude` or `copilot`, and its data folder no Copilot copy: there is no provider."""
    api = box.api
    for provider in ("claude", "copilot"):
        assert api.get(f"/api/providers/{provider}/status")["installed"] is False, provider
    app = register(box)
    api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    missing = {"copilot": "Copilot CLI is not here. Get the copy that comes with uiagent: `uiagent provider install copilot`",
               "claude": "Claude Code is not installed"}
    for provider, what in missing.items():
        chat = api.post(f"/api/apps/{app}/chats", {"provider": provider})["id"]
        said = api.call("POST", f"/api/apps/{app}/chat", {"chat_id": chat, "message": "Make a Script that opens a new tab"},
                        ok=None, raw=True)
        assert what in (said.decode("utf-8") if isinstance(said, bytes) else json.dumps(said)), said
    # an Exploration's Describe phase needs the LLM: the plan becomes a Survey and says why; nothing runs without a yes
    job = api.post(f"/api/apps/{app}/explore", {"mode": "general"})["job"]
    assert job["status"] == "awaiting_ok" and job["estimate"]["tokens"] == 0 and job["estimate"]["agent"] is False
    assert "Survey only" in job["estimate"]["text"] and "needs an LLM" in job["estimate"]["text"]
    assert box.background() == []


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


def _pages(api, app) -> dict:
    """Every page of the App Model as `GET .../model` lists it, with its text from `GET .../page`."""
    summary = api.get(f"/api/apps/{app}/model")
    return {p["path"]: api.get(f"/api/apps/{app}/page", query={"path": p["path"]})["text"] for p in summary["pages"]}


def _follow(api, app, jid, into: list):
    """Read a job's events (`GET .../jobs/<jid>/events`) into `into` on a thread of its own; returns the thread."""
    t = threading.Thread(target=lambda: into.extend(api.stream("GET", f"/api/apps/{app}/jobs/{jid}/events")), daemon=True)
    t.start()
    return t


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
    box.api.post("/api/background/close", {"pids": [npp.pid]})
    before = _settings(settings)
    model = box.dir / "model"
    model.mkdir()
    (model / "profile.json").write_text(json.dumps({"new_instance": [
        "${app_exe}", "-multiInst", "-nosession", f"-settingsDir={settings}"]}), encoding="utf-8")
    # the engine on the Box's hidden desktop (`box.api`): one on the user's desktop would attach to the user's Notepad++
    api = box.api
    app = register(box, model)
    playground = box.dir / "playground"            # with a playground, the Survey starts the app by profile.json
    playground.mkdir()
    reading = api.post(f"/api/apps/{app}/projects", {"path": str(playground), "playground": True})["job"]
    # adding a Project looks up to 10 s for the running app: over before the Survey starts it, else it writes a Project
    # profile, which an export leaves out (the pages compared below)
    api.stream("GET", f"/api/apps/{app}/jobs/{reading['id']}/events")
    assert api.get(f"/api/apps/{app}/jobs/{reading['id']}")["job"]["status"] == "failed"          # not running

    # the plan first: nothing runs until the yes
    planned = api.post(f"/api/apps/{app}/explore", {"mode": "survey", "budget": {"actions": 6, "seconds": 180}})["job"]
    assert "Survey" in planned["title"] and planned["status"] == "awaiting_ok"
    job = api.get(f"/api/apps/{app}/jobs")["jobs"][0]
    assert job["id"] == planned["id"] and job["status"] == "awaiting_ok" and box.background() == []

    with box.witness(process="notepad++.exe", wait=120, name="survey") as w:
        api.post(f"/api/apps/{app}/jobs/{job['id']}/start", {"new_instance": True})
        events = api.stream("GET", f"/api/apps/{app}/jobs/{job['id']}/events")
        assert events[-1]["type"] == "done" and events[-1]["ok"], events[-3:]
        done = api.get(f"/api/apps/{app}/jobs/{job['id']}")["job"]
        assert done["status"] == "done" and done["report"]["actions"] >= 3 and done["report"]["states_found"] >= 3, done
        last = w.until(lambda x: [e["name"] for e in find(x, role="tabitem")] == ["new 1"] and not _dialogs(x))
    shown = api.get(f"/api/apps/{app}/model")
    assert shown["states"] == done["report"]["states_found"]
    pages = _pages(api, app)
    seen = set().union(*map(_dialogs, w.trees()))
    found = named(seen, pages)
    assert found, f"no dialog the witness saw ({sorted(seen)}) has a Screen page: {sorted(pages)}"
    assert any(d in json.dumps(shown) for d in found)              # the summary names it too
    assert any(d in pages["index.md"] or any(d in t for p, t in pages.items() if p.startswith("areas/")) for d in found)
    # no open document changed: one tab, not modified, empty
    assert find(w.lines[last], role="window", name="new 1 - Notepad++")

    # a running Exploration followed by its id while it runs, and cancelled
    jid = api.post(f"/api/apps/{app}/explore", {"mode": "survey", "budget": {"actions": 40}})["job"]["id"]
    api.post(f"/api/apps/{app}/jobs/{jid}/start", {"new_instance": True})
    followed = []
    reader = _follow(api, app, jid, followed)
    time.sleep(5)
    api.post(f"/api/apps/{app}/jobs/{jid}/cancel")
    reader.join(300)
    assert not reader.is_alive() and followed[-1]["type"] == "done" and not followed[-1]["ok"], followed[-3:]
    job = api.get(f"/api/apps/{app}/jobs/{jid}")["job"]
    assert job["status"] == "cancelled" and job["report"]["actions"] < 40
    again = api.stream("GET", f"/api/apps/{app}/jobs/{jid}/events")          # picked up again by its id: from the start
    assert [e["type"] for e in again] == [e["type"] for e in followed]

    # export, and import into a clean data folder: the same pages, and it says what was added
    pages = _pages(api, app)                         # the cancelled Survey added to them
    zipped = api.get(f"/api/apps/{app}/model/export", raw=True)
    assert zipped[:2] == b"PK"
    clean = box.env(UIAGENT_STUDIO_DIR=box.dir / "clean" / "studio", UIAGENT_MODEL_DIR=box.dir / "clean" / "models",
                    UIAGENT_DOCS_ROOT=box.dir / "clean" / "docs")
    there = box.engine(env=clean)
    assert there.post("/api/apps", {"name": "Notepad++", "exe": str(NOTEPAD_PP)})["id"] == app
    assert there.get(f"/api/apps/{app}/model")["states"] == 0
    imported = there.post(f"/api/apps/{app}/model/import", data=zipped)
    assert imported["added"] > 0 and imported["upgraded"] == 0 and imported["manifest"]["app_version"].startswith("8.")
    same = there.post(f"/api/apps/{app}/model/import", data=zipped)
    assert (same["added"], same["upgraded"]) == (0, 0) and same["kept"] > 0              # the same again adds nothing
    assert _pages(there, app) == pages
    there.post("/api/engine/stop", {"force": True})

    # the Surveys changed no setting
    api.post("/api/background/close")
    assert box.background() == []
    assert not _changes(before, _settings(settings)), "\n".join(_changes(before, _settings(settings)))


def test_the_app_model_check_can_say_no(box):
    """The group's test that must fail: an App Model with nothing in it names no dialog, and a page it lacks is exit 1."""
    app = register(box)
    api = box.api
    assert api.get(f"/api/apps/{app}/model")["states"] == 0
    assert "screens/preferences.md" not in _pages(api, app)
    api.get(f"/api/apps/{app}/page", query={"path": "screens/preferences.md"}, ok=400)          # no such file
    assert not named({"Preferences"}, _pages(api, app))
