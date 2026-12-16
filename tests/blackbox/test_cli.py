"""Group "cli": the command line's contract on a few commands, as AGENT_MANUAL.md promises (COMMANDS, COMMAND REFERENCE):
`--json` prints one JSON object, exit 0 done, 1 failed (also wrong usage of a group's command), 2 a question whose
`answer` names the flag that answers it. The commands are a convenience over the API: they talk to the Box's engine
(`--url`), and what one does shows in the API. Studio's functions themselves are tested through the API in the other
groups."""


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
