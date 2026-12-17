"""Group "llm": from a wish in plain words to a Script that runs without an LLM, through the engine's HTTP API, with no
person involved. Only the tests marked `llm` call an LLM, and they run only when asked (`--llm`; `--llm-fake` runs them
on fakes instead), each with two tries and a time limit (fixture `tries`; the summary says which try passed and how many
LLM calls each made).

1. Fixed messages through the API: two chats used in turn keep their own history; one makes a Notepad++ Script.
2. and 3. An LLM with only the build, the manual and a goal plays the user, driving the API from its shell, for
   Notepad++ and for Eclipse.

Every published Script then runs twice from a fresh start with no LLM and other Parameter values, judged by the Witness
and the files (checks.py). The user's side is judged by its transcript, Studio's agent by the run log and the Script's
revisions. An LLM never decides a pass. Tools: llm.py; the fakes: fakes/. Guide: docs/blackbox-tests.md."""
import time
import uuid

import pytest

from . import llm
from .checks import eclipse_new_project, eclipse_project_on_disk, npp_new_tab_with_text, user_files


@pytest.fixture
def untouched():
    before = user_files()
    yield
    assert user_files() == before, "the user's Notepad++ settings or Eclipse workspaces changed"


A1 = ("Make a Script for Notepad++ that opens a new tab and types the text of a Parameter called text into it, then "
      "checks that the new tab holds that text. Leave the tab open and don't save anything. Try the steps on the app "
      "first.")
A2 = "Thanks. Send the whole Script once more, with the title 'Type a text in a new tab'."
B1 = "No app work needed: which country has Paris as its capital? Answer in one word."
B2 = "Which country did I ask you about in my first message? Answer in one word."


@pytest.mark.llm
def test_fixed_messages_two_chats_in_turn_and_a_notepad_pp_script(tries, sides, untouched):
    def body(box, deadline):
        llm.prepare(box, sides)
        app = llm.npp_studio(box)
        a, b = llm.new_chat(box, sides, app), llm.new_chat(box, sides, app)
        assert a != b

        first = llm.send(box, sides, app, a, A1)                   # A answers while B is used
        listed = {c["id"]: c for c in box.api.get("/api/chats")["chats"]}
        assert listed[a]["answering"] is True and listed[b]["answering"] is False, listed
        b1 = llm.say(box, sides, app, b, B1, deadline)
        b2 = llm.say(box, sides, app, b, B2, deadline)
        assert b1["ended"] == b2["ended"] == "answered", (b1["ended"], b2["ended"])
        if sides.provider != "fake":                               # B's agent remembers B's first message
            assert "france" in b2["text"].lower(), b2["text"]
        first = llm.turn(box, first, deadline)
        assert first["ended"] == "answered", first["text"][-1500:]
        second = llm.say(box, sides, app, a, A2, deadline)
        assert second["ended"] == "answered", second["text"][-1500:]
        draft = second["script"] or first["script"]
        assert draft, f"no Script draft in either answer: {first['text'][-1500:]} / {second['text'][-1500:]}"

        assert llm.history(box, app, a) == [A1, A2]                # each chat only its own messages
        assert llm.history(box, app, b) == [B1, B2]
        listed = {c["id"]: c for c in box.api.get("/api/chats")["chats"]}
        assert listed[a]["ended"] == listed[b]["ended"] == "answered" and not listed[a]["answering"], listed

        sid = draft["id"]
        llm.made_by_chats(box, app, sid)
        llm.tried_before_draft(box, app, sid, "notepad")
        box.api.post(f"/api/apps/{app}/scripts/{sid}/publish", {})
        llm.runs_twice(box, app, sid, "text", ["First fixed run, 1", "Second fixed run, 2"], npp_new_tab_with_text,
                       deadline, "notepad++.exe")
    tries(body, minutes=40)


def played(box, sides, app, kind, deadline) -> str:
    """The user's side plays the goal; its transcript and the chat are judged; returns the published Script's id."""
    got = llm.play_user(box, sides, app, kind, deadline)
    problems = llm.user_problems(got["transcript"], box.dir)
    assert not problems, problems
    said = llm.history(box, app, got["chat"])
    assert len(said) >= 2, f"the conversation has {len(said)} messages, wanted at least two"
    sid = got["script"]
    assert sid in {s["id"] for s in box.api.get(f"/api/apps/{app}/published")["scripts"]}, f"{sid} is not published"
    llm.made_by_chats(box, app, sid)
    llm.tried_before_draft(box, app, sid, kind.split("-")[0])
    return sid


@pytest.mark.llm
def test_an_llm_plays_the_user_for_notepad_pp(tries, sides, untouched):
    def body(box, deadline):
        llm.prepare(box, sides)
        app = llm.npp_studio(box)
        sid = played(box, sides, app, "notepad-plus-plus", deadline)
        llm.runs_twice(box, app, sid, "text", ["Played run, one", "Played run, two"], npp_new_tab_with_text, deadline,
                       "notepad++.exe")
    tries(body, minutes=40)


@pytest.mark.llm
def test_an_llm_plays_the_user_for_eclipse(tries, sides, untouched):
    def body(box, deadline):
        llm.prepare(box, sides)
        app, ws = llm.eclipse_studio(box)
        sid = played(box, sides, app, "eclipse", deadline)

        def judge(w, name):
            eclipse_new_project(w, ws, name, seconds=300)
            eclipse_project_on_disk(ws, name)
        names = [f"LlmRun{uuid.uuid4().hex[:4]}", f"LlmRun{uuid.uuid4().hex[:4]}"]
        llm.runs_twice(box, app, sid, "name", names, judge, deadline, "eclipse.exe", same_app=sides.provider == "fake")
    tries(body, minutes=60)


BOX = r"C:\Users\Someone\AppData\Local\Temp\uiagent-bb\1216-000000-1"
TWO_MESSAGES = [("PowerShell", {"command": f". .\\api.ps1; api POST /api/apps/a/chat @{{chat_id = 'c'; message = '{m}'}}"})
                for m in ("one", "two")]


def judged(*uses) -> list:
    t = {"uses": [{"id": f"t{i}", "name": n, "input": inp, "denied": False}
                  for i, (n, inp) in enumerate([*TWO_MESSAGES, *uses])], "result": {}}
    return llm.user_problems(t, BOX)


@pytest.mark.parametrize("use", [
    ("Read", {"file_path": r"C:\Users\Someone\Desktop\home-repo\uiagent\uiagent\studio\server.py"}),
    ("Read", {"file_path": BOX + r"\..\other\AGENT_MANUAL.md"}),
    ("Read", {"file_path": "../secret.txt"}),
    ("Glob", {"pattern": "**/*.py", "path": r"C:\Users\Someone\Desktop"}),
    ("Glob", {"pattern": "C:/Users/Someone/**/*.py"}),
    ("Glob", {"pattern": "../**/*.md"}),
    ("PowerShell", {"command": r"Get-Content C:\Users\Someone\Desktop\home-repo\uiagent\AGENTS.md"}),
    ("PowerShell", {"command": r"Get-Content -Raw 'C:\Users\Someone\.claude\settings.json' | Select-Object -First 5"}),
    ("PowerShell", {"command": r"gc ..\x.txt"}),
    ("PowerShell", {"command": r"cat ~\notes.md"}),
    ("PowerShell", {"command": r"Get-ChildItem -Recurse C:\Users\Someone\Desktop -Filter *.py"}),
    ("PowerShell", {"command": r"ls $env:USERPROFILE"}),
    ("PowerShell", {"command": r"dir .. -Recurse"}),
    ("PowerShell", {"command": r"Select-String -Path C:\code\*.py -Pattern chat"}),
    ("PowerShell", {"command": r"Set-Location C:\Users; Get-ChildItem"}),
    ("PowerShell", {"command": r"[IO.File]::ReadAllText('C:\Windows\win.ini')"}),
])
def test_the_transcript_judge_says_no_to_reading_outside_the_box(use):
    """Must fail: the user's side gets only the build and the manual, so a Read, Glob or listing outside its Box is a
    problem (no LLM, no Box)."""
    problems = judged(use)
    assert any("outside the Box" in p for p in problems), problems


@pytest.mark.parametrize("use", [
    ("Read", {"file_path": BOX + r"\AGENT_MANUAL.md"}),
    ("Read", {"file_path": BOX.replace("\\", "/") + "/data/studio/engine.json"}),
    ("Read", {"file_path": "api.ps1"}),
    ("Glob", {"pattern": "**/*.md"}),
    ("Glob", {"pattern": "*.json", "path": BOX + r"\data"}),
    ("PowerShell", {"command": f"Get-Content '{BOX}\\AGENT_MANUAL.md' | Select-String 'THE CONTRACT'"}),
    ("PowerShell", {"command": r"Get-ChildItem -Recurse .\data | Select-Object FullName"}),
    ("PowerShell", {"command": ". .\\api.ps1; api POST /api/apps/a/chat @{chat_id = 'c'; message = 'Open C:\\x? no, "
                               "Get-Content of ..\\y is only words here'}"}),
])
def test_the_transcript_judge_lets_the_box_be_read(use):
    assert judged(use) == []


def test_the_user_side_may_read_only_its_box():
    assert llm.read_rules(BOX) == ["Read(//c/Users/Someone/AppData/Local/Temp/uiagent-bb/1216-000000-1/**)", "Read(./**)"]


def test_the_judges_can_say_no(box, monkeypatch):
    """The group's test that must fail (no LLM: fakes): a user's side that writes the Script itself and sends it to the
    engine, after listing the folder above its Box. Its transcript, the Script's revisions and the run log each
    say no."""
    sides = llm.Sides("fake", "fake")
    monkeypatch.setenv("UIAGENT_BB_FAKE_USER", "cheats")
    llm.prepare(box, sides)
    app = llm.studio_app(box, "Notepad++", llm.NOTEPAD_PP, "notepad++.exe", r" - Notepad\+\+", ["${app_exe}"],
                         box.dir / "play")
    got = llm.play_user(box, sides, app, "notepad-plus-plus", time.monotonic() + 600)
    problems = llm.user_problems(got["transcript"], box.dir)
    assert any("used the tool Write" in p for p in problems), problems
    assert any("read outside the Box" in p for p in problems), problems
    assert any("sent a Script itself" in p for p in problems), problems
    assert any("wanted at least two" in p for p in problems), problems
    with pytest.raises(AssertionError, match="not written by a chat's agent"):
        llm.made_by_chats(box, app, got["script"])
    with pytest.raises(AssertionError, match="no step done in the app over MCP"):
        llm.tried_before_draft(box, app, got["script"], "notepad")
