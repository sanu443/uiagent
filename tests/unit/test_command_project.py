"""`uiagent project ...` against Studio's HTTP API with the fake app (uiagent/commands/project.py)."""
import pytest

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_project_explore import blocks_app
from .test_studio_projects import GENERAL, PC, Proj


@pytest.fixture
def studio(dirs):  # noqa: F811
    """A server with the app "fake", whose program shows the Project alpha."""
    s = Proj(FakeProvider(), PC())
    s.path = dirs / "work" / "alpha"
    s.path.mkdir(parents=True)
    s.pc.app = blocks_app(str(s.path), ["DB1", "DB2"])
    assert s("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]["id"] == "fake"
    yield s
    s.httpd.shutdown()


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


def test_a_project_is_imported_from_a_relative_path_and_listed(cli, studio, monkeypatch):
    monkeypatch.chdir(studio.path.parent)                 # the engine's folder is another one
    code, data = cli.json("project", "import", "fake", "alpha")
    assert code == 0
    p = data["project"]
    assert (p["id"], p["name"], p["path"], p["playground"]) == ("alpha", "alpha", str(studio.path), False)
    code, data = cli.json("project", "list", "fake")
    assert code == 0 and [x["id"] for x in data["projects"]] == ["alpha"]
    out = cli("project", "list", "fake")[1]
    assert "alpha" in out and str(studio.path) in out
    assert cli("project", "import", "fake", "nowhere")[0] == 1
    assert cli("project", "list", "no-such-app")[0] == 1


def test_importing_reads_the_open_project_and_follow_waits_for_it(cli, studio):
    code, out, _ = cli("project", "import", "fake", str(studio.path), "--playground", "--name", "Play", "--follow")
    assert code == 0 and "(playground)" in out and "Reading Play done: " in out
    code, data = cli.json("project", "show", "fake", "play")
    assert code == 0 and data["project"]["playground"] is True
    assert data["profile"]["entries"]["Data blocks"]["value"] == ["DB1", "DB2"]
    out = cli("project", "show", "fake", "play")[1]
    assert "Data blocks: DB1, DB2" in out


def test_without_follow_the_import_names_the_command_that_follows_the_reading(cli, studio):
    out = cli("project", "import", "fake", str(studio.path))[1]
    [command] = [line.split("uiagent ", 1)[1] for line in out.splitlines() if "explore follow" in line]
    code, out, _ = cli(*command.split())
    assert code == 0 and "Reading alpha done: " in out


def test_a_project_stays_imported_when_the_app_is_not_running_and_can_be_explored_later(cli, studio):
    app, studio.pc.app = studio.pc.app, None
    code, data = cli.json("project", "import", "fake", str(studio.path), "--follow")
    assert code == 0 and data["project"]["id"] == "alpha"
    assert data["job"]["status"] == "failed" and "not running" in data["job"]["line"]
    code, data = cli.json("project", "explore", "fake", "alpha", "--follow")
    assert code == 1 and "not running" in data["error"] and data["job"]["status"] == "failed"
    studio.pc.app = app
    code, data = cli.json("project", "explore", "fake", "alpha", "--follow")
    assert code == 0 and data["job"]["status"] == "done" and data["job"]["report"]["lists"]["Data blocks"] == 2


def test_a_project_is_renamed_marked_as_playground_and_forgotten(cli, studio):
    cli("project", "import", "fake", str(studio.path))
    other = studio.path.parent / "beta"
    other.mkdir()
    cli("project", "import", "fake", str(other), "--playground")
    code, data = cli.json("project", "change", "fake", "alpha", "--name", "First", "--playground")
    assert code == 0 and (data["project"]["name"], data["project"]["playground"]) == ("First", True)
    marks = {p["id"]: p["playground"] for p in cli.json("project", "list", "fake")[1]["projects"]}
    assert marks == {"alpha": True, "beta": False}                       # one playground per app
    data = cli.json("project", "change", "fake", "alpha", "--no-playground")[1]
    assert (data["project"]["name"], data["project"]["playground"]) == ("First", False)
    assert cli("project", "change", "fake", "alpha")[0] == 1             # nothing to change
    code, out, _ = cli("project", "forget", "fake", "beta")
    assert code == 0 and str(other) in out and other.is_dir()
    assert [p["id"] for p in cli.json("project", "list", "fake")[1]["projects"]] == ["alpha"]
    assert cli("project", "forget", "fake", "beta")[0] == 1


def test_a_project_shows_its_scripts_and_is_not_forgotten_while_it_has_one(cli, studio):
    cli("project", "import", "fake", str(studio.path))
    script = {**GENERAL, "title": "Only here", "scope": "project", "project": "alpha"}
    assert studio("POST", "/api/apps/fake/scripts", {"script": script})[0] == 200
    code, data = cli.json("project", "show", "fake", "alpha")
    assert code == 0 and [s["title"] for s in data["scripts"]] == ["Only here"]
    assert "Only here" in cli("project", "show", "fake", "alpha")[1]
    code, data = cli.json("project", "forget", "fake", "alpha")
    assert code == 1 and "Scripts" in data["error"]
