"""`uiagent model ...` against Studio's HTTP API: read, export and import the App Model (uiagent/commands/model.py)."""
import pytest

from .commandline import Cli
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_jobs import Studio


@pytest.fixture
def cli(dirs, capsys):  # noqa: F811
    s = Studio()
    s("POST", "/api/apps", {"name": "Fake"})
    yield Cli(s.base, capsys)
    s.httpd.shutdown()


def explored(cli):
    assert cli("explore", "plan", "fake", "--actions", "4", "--yes", "--follow")[0] == 0


def test_the_app_model_is_summarised_and_its_pages_read(cli, dirs):  # noqa: F811
    code, out, _ = cli("model", "show", "fake")
    assert code == 0 and "uiagent explore plan fake" in out               # nothing learned yet
    explored(cli)
    code, data = cli.json("model", "show", "fake")
    assert code == 0 and data["states"] >= 2 and "index.md" in [p["path"] for p in data["pages"]]
    out = cli("model", "show", "fake")[1]
    assert str(dirs / "models" / "fake") in out and "index.md" in out and "States" in out
    code, out, _ = cli("model", "page", "fake", "index.md")
    assert code == 0 and out.startswith("# App Model: Fake")
    assert cli.json("model", "page", "fake", "index.md")[1]["text"] == out.rstrip("\n") + "\n"
    assert cli("model", "page", "fake", "areas/none.md")[0] == 1
    assert cli("model", "page", "fake", "../../studio/apps.json")[0] == 1


def test_an_export_is_imported_and_says_what_was_added_upgraded_and_kept(cli, dirs, monkeypatch):  # noqa: F811
    explored(cli)
    cli("app", "add", "Copy", "--exe", r"C:\x\copy.exe")
    monkeypatch.chdir(dirs)
    code, data = cli.json("model", "export", "fake")
    assert code == 0 and data["file"] == str(dirs / "fake-app-model.zip") and data["manifest"]["app"] == "Fake"
    code, data = cli.json("model", "export", "fake")
    assert code == 2 and data["answer"] == "--overwrite"                      # the file is there
    code, out, _ = cli("model", "export", "fake", "--out", str(dirs / "fake-app-model.zip"), "--overwrite")
    assert code == 0 and "app version" in out

    code, first = cli.json("model", "import", "copy", "fake-app-model.zip")
    assert code == 0 and first["added"] > 0 and (first["upgraded"], first["kept"]) == (0, 0)
    code, out, _ = cli("model", "import", "copy", "fake-app-model.zip")
    assert code == 0 and f"0 added, 0 upgraded, {first['added']} kept" in out
    assert cli.json("model", "show", "copy")[1]["states"] == cli.json("model", "show", "fake")[1]["states"]


def test_what_cannot_be_exported_or_imported_fails(cli, dirs):  # noqa: F811
    code, data = cli.json("model", "export", "fake", "--out", str(dirs / "x.zip"))
    assert code == 1 and "no App Model" in data["error"] and not (dirs / "x.zip").exists()
    (dirs / "bad.zip").write_bytes(b"not a zip")
    assert cli("model", "import", "fake", str(dirs / "bad.zip"))[0] == 1
    assert cli("model", "import", "fake", str(dirs / "missing.zip"))[0] == 1


def test_the_bundled_sample_can_be_exported_and_imported(cli, dirs):  # noqa: F811
    """Its hand-written graph.json leaves out what the crawler always writes."""
    cli("app", "sample")
    code, data = cli.json("model", "export", "eclipse-sample", "--out", str(dirs / "s.zip"))
    assert code == 0, data
    code, data = cli.json("model", "import", "fake", str(dirs / "s.zip"))
    assert code == 0, data
    assert (data["added"], data["upgraded"], data["kept"]) == (40, 0, 0)  # 11 States, 14 Transitions, 13 Frontier items, 2 Capabilities
    code, data = cli.json("model", "import", "eclipse-sample", str(dirs / "s.zip"))
    assert code == 0 and (data["added"], data["kept"]) == (0, 40)
    assert "create_java_project" in cli("model", "page", "fake", "areas/unsorted.md")[1]
    # a Survey of it, as after `app sample` with Eclipse open, also writes its pages
    code, data = cli.json("explore", "plan", "eclipse-sample", "--mode", "survey", "--actions", "3", "--yes", "--follow")
    assert code == 0, data
