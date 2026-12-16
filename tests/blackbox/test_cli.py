"""Group "cli": the command line's contract on a few commands, as AGENT_MANUAL.md promises (COMMANDS, COMMAND REFERENCE):
`--json` prints one JSON object, exit 0 done, 1 failed (also wrong usage of a group's command), 2 a question whose
`answer` names the flag that answers it. The commands are a convenience over the API: they talk to the Box's engine
(`--url`), and what one does shows in the API. Studio's functions themselves are tested through the API in the other
groups. The reading commands' exit codes are here; what they read is tested through the read routes (group "reading")."""
import pytest

NOWHERE = "^no window has this title 7f3a$"


def test_a_command_prints_json_and_its_result_shows_in_the_api(box):
    url = box.api.url
    added = box.run("app", "add", "Cli", "--exe", box.dir / "bb-nothing.exe", "--json", "--url", url).json()
    assert added["app"]["id"] == "cli"
    assert [a["id"] for a in box.api.get("/api/state")["apps"]] == ["cli"]
    listed = box.run("app", "list", "--json", "--url", url).json()
    assert [a["id"] for a in listed["apps"]] == ["cli"]
    plain = box.run("app", "list", "--url", url).out
    assert "Cli" in plain and not plain.lstrip().startswith("{")


def test_a_question_is_exit_2_naming_its_flag_and_nothing_is_done(box):
    """No App Model: a new chat asks "explore this app first?" and names both flags; the flag answers it."""
    url = box.api.url
    box.api.post("/api/apps", {"name": "Cli", "exe": str(box.dir / "bb-nothing.exe")})
    asked = box.run("chat", "new", "cli", "--json", "--url", url, ok=2).json()
    assert asked["ok"] is False and "--no-explore" in asked["answer"] + asked["question"], asked
    assert box.api.get("/api/chats")["chats"] == []                                       # nothing was made
    made = box.run("chat", "new", "cli", "--no-explore", "--json", "--url", url).json()["chat"]
    assert [c["id"] for c in box.api.get("/api/chats")["chats"]] == [made["id"]]
    assert box.api.get("/api/apps/cli/explore-first")["answer"] == "no"


def test_a_failure_and_wrong_usage_are_exit_1_with_the_error(box):
    """The group's test that must fail: a Script that isn't there is exit 1, and so is an option a group's command
    doesn't have; a single command's wrong usage is exit 2. Each names what is wrong."""
    url = box.api.url
    box.api.post("/api/apps", {"name": "Cli", "exe": str(box.dir / "bb-nothing.exe")})
    failed = box.run("script", "show", "cli", "no-such-script", "--json", "--url", url, ok=1).json()
    assert failed["ok"] is False and "no-such-script" in failed["error"], failed
    wrong = box.run("app", "list", "--no-such-option", "--url", url, ok=1)
    assert "--no-such-option" in wrong.out + wrong.err
    single = box.run("windows", "--no-such-option", ok=2)                                  # a single command: usage is 2
    assert "--no-such-option" in single.out + single.err


@pytest.mark.parametrize("command", [("snapshot",), ("describe", "button"), ("tree", "--wait", "1")], ids=lambda c: c[0])
def test_a_reading_command_with_no_matching_window_is_exit_1(box, command):
    r = box.run(*command, "--window", NOWHERE, "--background", ok=1)
    assert "no window matches" in r.err and r.out.strip() == ""


@pytest.mark.parametrize("args", [("tree", "--bogus"), ("find", "--background"), ("describe",), ("snapshot", "--interactive", "x")],
                         ids=lambda a: " ".join(a))
def test_a_reading_commands_wrong_usage_is_exit_2(box, args):
    assert "usage:" in box.run(*args, ok=2).err


def test_without_an_app_model_the_commands_ask_naming_both_flags(box):
    """The commands' side of "explore this app first?" (the API's: group "exploration"): exit 2, both flags named."""
    app = box.add_app("Notepad++", box.dir / "bb-nothing.exe", window=r" - Notepad\+\+", model_dir=box.dir / "model")
    for command in (("chat", "new", app), ("author", "new", app),
                    ("call", "ui_start", "--app", app, "--background")):
        asked = box.run(*command, ok=2)
        said = asked.out + asked.err
        assert "no App Model" in said and "--explore" in said and "--no-explore" in said, command
    assert box.background() == [] and box.api.get("/api/chats")["chats"] == []


def test_the_author_client_says_what_is_missing_without_a_provider(box):
    app = box.add_app("Cli", box.dir / "bb-nothing.exe")
    box.api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    box.run("author", "new", app, "--provider", "claude")
    said = box.run("author", "say", "Make a Script that opens a new tab", ok=1)
    assert "Claude Code is not installed" in said.out + said.err, said


def test_engine_start_finds_the_engine_that_runs(box):
    """A command never starts a second engine for a data folder: `engine start` names the one that runs."""
    first = box.api.get("/api/engine")
    again = box.run("engine", "start", "--background", "--json").json()
    assert again["started"] is False and again["pid"] == first["pid"], again
