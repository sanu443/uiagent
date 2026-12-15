"""`uiagent params ...` (a Script's Parameter files) against Studio's HTTP API (uiagent/commands/params.py)."""
import json

import pytest

from .commandline import Cli
from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_params import MORE, Run


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Run(FakeProvider())
    yield s
    s.httpd.shutdown()


@pytest.fixture
def script(studio):
    """(app id, Script id) of a Script with text, choice, checkbox, checklist and folder Parameters."""
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "process": "fake.exe"})[1]["id"]
    return a, studio("POST", f"/api/apps/{a}/scripts", {"script": MORE})[1]["id"]


@pytest.fixture
def cli(studio, capsys):
    return Cli(studio.base, capsys)


def stored(studio, script):
    a, sid = script
    return {f"{x['scope']}/{x['id']}": x for x in studio("GET", f"/api/apps/{a}/scripts/{sid}/sets")[1]["sets"]}


def test_a_parameter_file_is_created_for_either_scope_and_listed(cli, studio, script):
    code, data = cli.json("params", "create", *script, "Small one", "--param", "name=A=B", "--param", "sample=yes",
                          "--param", "modules=Core, UI")
    assert code == 0 and data["file"]["scope"] == "author" and data["file"]["id"] == "small-one"
    assert cli("params", "create", *script, "Mine", "--scope", "operator", "--param", "name=Me", "--default")[0] == 0
    assert stored(studio, script)["author/small-one"]["values"] == {"name": "A=B", "sample": True, "modules": ["Core", "UI"]}
    assert stored(studio, script)["operator/mine"]["default"]
    code, out, _ = cli("params", "list", *script)
    assert code == 0 and "author/small-one" in out and "A=B" in out
    [mine] = [x for x in out.splitlines() if x.startswith("operator/mine")]
    assert "Mine" in mine and "default" in mine
    assert [x["id"] for x in cli.json("params", "list", *script)[1]["files"]] == ["small-one", "mine"]


def test_a_parameter_file_is_changed_renamed_and_deleted_and_what_is_left_out_stays(cli, studio, script, tmp_path):
    cli("params", "create", *script, "Small", "--param", "name=One", "--param", "template=Library")
    f = tmp_path / "v.json"
    f.write_bytes(b"\xef\xbb\xbf" + json.dumps({"name": "Two", "sample": True}).encode())       # PowerShell's BOM
    code, data = cli.json("params", "change", *script, "author/small", "--file", str(f), "--param", "sample=false",
                          "--name", "Tiny")
    assert code == 0 and data["file"]["name"] == "Tiny"
    assert data["file"]["values"] == {"name": "Two", "template": "Library", "sample": False}
    code, data = cli.json("params", "change", *script, "author/small", "--unset", "template")
    assert code == 0 and "template" not in data["file"]["values"] and data["file"]["name"] == "Tiny"
    assert cli("params", "delete", *script, "author/small")[0] == 0 and stored(studio, script) == {}


def test_the_authors_default_ships_and_this_pcs_choice_wins(cli, studio, script):
    for name in ("One", "Two"):
        cli("params", "create", *script, name, "--param", f"name={name}")
    assert cli.json("params", "change", *script, "author/one", "--default")[1]["file"]["default"]
    assert cli.json("params", "change", *script, "author/two", "--default-here")[1]["file"]["default"]
    code, out, _ = cli("params", "change", *script, "author/one", "--default")      # the Author's, but not used here
    assert code == 0 and "author/two" in out and "this PC" in out
    assert stored(studio, script)["author/two"]["default"]


@pytest.mark.parametrize("args, said", [
    (("create", "X", "--param", "nmae=1"), "nmae"),                     # the API would drop it without a word
    (("create", "X", "--param", "name"), "NAME=VALUE"),
    (("create", "X", "--param", "sample=maybe"), "sample"),
    (("create", "X", "--file", "nowhere.json"), "nowhere.json"),
    (("create", " "), "name"),
    (("change", "author/small"), "nothing to change"),
    (("change", "author/none", "--name", "Y"), "author/small"),         # says which there are
    (("delete", "small/x"), "author/small"),
])
def test_what_cannot_be_done_is_said_and_changes_nothing(cli, studio, script, args, said):
    cli("params", "create", *script, "Small", "--param", "name=One")
    before = stored(studio, script)
    code, data = cli.json("params", args[0], *script, *args[1:])
    assert code == 1 and said in data["error"]
    assert stored(studio, script) == before
