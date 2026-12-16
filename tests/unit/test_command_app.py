"""`uiagent app ...` against Studio's HTTP API (uiagent/commands/app.py)."""
import pytest

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import Studio


@pytest.fixture
def cli(dirs, capsys):  # noqa: F811
    s = Studio(FakeProvider())
    yield Cli(s.base, capsys)
    s.httpd.shutdown()


@pytest.fixture
def programs(monkeypatch):
    """What this PC has installed."""
    from uiagent.studio import store as S
    found = [{"name": "Notepad++", "exe": r"C:\npp\notepad++.exe", "process": "notepad++.exe", "window": "Notepad++",
              "source": "Start menu"},
             {"name": "Notepad", "exe": r"C:\Windows\notepad.exe", "process": "notepad.exe", "window": "Notepad",
              "source": "PATH"}]
    monkeypatch.setattr(S, "find_programs", lambda q: [p for p in found if q.lower() in p["name"].lower()])


def test_an_app_is_added_by_its_exe_and_listed(cli):
    code, out, _ = cli("app", "add", "Editor", "--exe", r"C:\x\editor.exe", "--window", "Ed.*")
    assert code == 0 and "editor" in out
    code, data = cli.json("app", "list")
    assert code == 0 and data["ok"] is True
    [a] = data["apps"]
    assert (a["id"], a["name"], a["exe"], a["process"], a["window"]) == \
        ("editor", "Editor", r"C:\x\editor.exe", "editor.exe", "Ed.*")
    assert "editor" in cli("app", "list")[1]


def test_the_window_pattern_is_kept_as_given(cli):
    assert cli.json("app", "add", "Ed", "--exe", r"C:\x\ed.exe", "--window", " - Ed$")[1]["app"]["window"] == " - Ed$"


def test_a_program_that_is_not_there_is_added_with_a_warning(cli, tmp_path):
    said = cli("app", "add", "Editor", "--exe", str(tmp_path / "no.exe"))
    assert said[0] == 0 and "no such file" in said[1]
    (tmp_path / "yes.exe").write_text("")
    assert "no such file" not in cli("app", "change", "editor", "--exe", str(tmp_path / "yes.exe"))[1]
    assert "no such file" not in cli("app", "add", "Settings", "--exe", "ms-settings:")[1]


def test_find_lists_programs_and_add_registers_the_one_with_that_name(cli, programs):
    code, out, _ = cli("app", "find", "notepad")
    assert code == 0 and r"C:\npp\notepad++.exe" in out and r"C:\Windows\notepad.exe" in out
    code, data = cli.json("app", "add", "notepad++")
    assert code == 0 and data["app"]["exe"] == r"C:\npp\notepad++.exe" and data["app"]["name"] == "Notepad++"
    assert "job" not in data["app"]                       # no web research or Survey unless asked


def test_an_ambiguous_name_is_a_question_and_an_unknown_one_fails(cli, programs):
    code, data = cli.json("app", "add", "note")
    assert code == 2 and data["ok"] is False and data["answer"] == "--exe"
    assert [p["name"] for p in data["programs"]] == ["Notepad++", "Notepad"]
    code, out, err = cli("app", "add", "note")
    assert code == 2 and "--exe" in out + err and r"C:\npp\notepad++.exe" in out + err
    code, data = cli.json("app", "add", "nothing like it")
    assert code == 1 and "--exe" in data["error"]
    assert cli.json("app", "list")[1]["apps"] == []


def test_change_keeps_the_other_fields_and_forget_leaves_the_files(cli, dirs):  # noqa: F811
    cli("app", "add", "Editor", "--exe", r"C:\x\editor.exe", "--window", "Ed.*")
    code, data = cli.json("app", "change", "editor", "--name", "My Editor")
    assert code == 0
    assert (data["app"]["id"], data["app"]["name"], data["app"]["window"]) == ("editor", "My Editor", "Ed.*")
    data = cli.json("app", "change", "editor", "--exe", r"C:\y\other.exe")[1]
    assert data["app"]["process"] == "other.exe"          # follows the new program
    code, data = cli.json("app", "change", "missing", "--name", "x")
    assert code == 1 and "editor" in data["error"]        # names the apps there are
    code, out, _ = cli("app", "forget", "editor")
    assert code == 0 and (dirs / "models" / "editor").is_dir() and str(dirs / "models" / "editor") in out
    assert cli.json("app", "list")[1]["apps"] == []
    assert cli("app", "forget", "editor")[0] == 1


def test_the_eclipse_sample_can_be_loaded(cli):
    code, data = cli.json("app", "sample")
    assert code == 0 and data["app"]["id"] == "eclipse-sample"


def test_wrong_usage_fails_with_1_because_2_is_a_question(cli):
    code, out, err = cli("app", "add", "--nonsense")
    assert code == 1 and "--nonsense" in err
