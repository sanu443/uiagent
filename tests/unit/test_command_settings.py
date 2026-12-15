"""`uiagent settings ...` against Studio's HTTP API (uiagent/commands/settings.py)."""
from .test_command_app import cli  # noqa: F401 - fixture
from .test_studio import dirs  # noqa: F401 - fixture


def test_settings_are_shown_and_changed(cli):  # noqa: F811
    code, data = cli.json("settings", "show")
    assert code == 0 and data["settings"]["provider"] == "copilot"
    code, out, _ = cli("settings", "set", "provider=claude", "models.claude=opus", "chat_context_chars=5000",
                       "tools=ui_find,ui_snapshot", r"docs_root=C:\my docs")
    assert code == 0 and "claude" in out
    s = cli.json("settings", "show")[1]["settings"]
    assert (s["provider"], s["chat_context_chars"], s["tools"], s["docs_root"]) == \
        ("claude", 5000, ["ui_find", "ui_snapshot"], r"C:\my docs")
    assert s["models"] == {"copilot": None, "claude": "opus"}                # the other provider's model stays
    cli("settings", "set", "models.claude=")                                 # empty: back to the provider's default
    assert cli.json("settings", "show")[1]["settings"]["models"]["claude"] is None


def test_a_wrong_setting_changes_nothing(cli):  # noqa: F811
    before = cli.json("settings", "show")[1]["settings"]
    for wrong, hint in (("colour=red", "sidebar"), ("provider=gemini", "claude"), ("sidebar=top", "left"),
                        ("chat_context_chars=many", "number"), ("tools=ui_nope", "ui_nope"),
                        ("models.gemini=x", "models.claude"), ("provider", "KEY=VALUE")):
        code, data = cli.json("settings", "set", "docs_root=C:\\x", wrong)
        assert code == 1 and hint in data["error"], wrong
    assert cli.json("settings", "show")[1]["settings"] == before


def test_the_tools_a_chat_can_use_are_listed(cli):  # noqa: F811
    code, data = cli.json("settings", "tools")
    kinds = {t["name"]: t["kind"] for t in data["tools"]}
    assert code == 0 and kinds["ui_snapshot"] == "read" and kinds["ui_act"] == "act"
    assert "ui_snapshot" in cli("settings", "tools")[1]
