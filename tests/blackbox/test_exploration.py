"""Group "exploration": "explore this app first?", an Exploration (a Survey, no LLM) of Notepad++ on the hidden desktop and
the App Model it leaves, App Model export and import, and what the commands that need an LLM say when there is none
(the Box hides every provider). As AGENT_MANUAL.md promises: EXPLORATION AND THE APP MODEL, WITHOUT CLAUDE OR COPILOT CLI,
COMMAND REFERENCE (`explore`, `model`). Exit codes: 0 done, 1 failed (also a cancelled job's `follow`), 2 a question."""
import pytest

from .box import NOTEPAD_PP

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
