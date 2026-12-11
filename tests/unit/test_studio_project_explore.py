"""Project Exploration and live checklists (ticket 15), through the Studio HTTP API with the fake app.

Importing a Project starts a read-only Project Exploration job: it reads the lists the app shows for the open
Project (a project explorer, a data block list) and writes the Project profile, a cache kept apart from the App
Model's knowledge. A checklist or choice Parameter that declares where its options come from (`source`) gets them
from the running app when the form opens; the cached profile is used only when the app isn't running, and the form
says so. Validation uses the same items.
"""
import json
import urllib.request
from pathlib import Path

import pytest

from uiagent.model import Node

from .fakeprovider import FakeProvider
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_projects import PC, Proj, project_app
from .test_studio_scripts import events

BLOCKS = 'tree "Data blocks"'
# A Script ticking data blocks of the open Project: the agent declared where the checklist's items come from.
PICK = {"title": "Select data blocks", "group": "Blocks",
        "params": [{"name": "blocks", "label": "Data blocks", "kind": "checklist", "source": {"list": BLOCKS}},
                   {"name": "mode", "label": "Mode", "kind": "choice", "options": ["Fast", "Full"],
                    "default": "Fast"}],
        "steps": [{"do": "select", "target": 'treeitem "${blocks}"', "each": "blocks"}]}


def blocks_app(open_path, items):
    """The fake app with `open_path` open, its main window showing the Project's data blocks."""
    app = project_app(open_path)
    tree = Node(role="tree", name="Data blocks")
    for name in items:
        tree.add(Node(role="treeitem", name=name, patterns=("select",)))
    app.main.root.add(tree)
    return app


def set_blocks(app, items):
    tree = next(n for n in app.main.root.walk() if n.role == "tree" and n.name == "Data blocks")
    tree.children.clear()
    for name in items:
        tree.add(Node(role="treeitem", name=name, patterns=("select",)))


class Box(Proj):
    def follow(self, app_id, job_id):
        """A job's event stream until it ends."""
        with urllib.request.urlopen(f"{self.base}/api/apps/{app_id}/jobs/{job_id}/events", timeout=30) as r:
            return events(r.read().decode())


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Box(FakeProvider(), PC())
    yield s
    s.httpd.shutdown()


def imported(studio, dirs, items=("DB1", "DB2")):  # noqa: F811
    """An app, its Project alpha (open in the running app with `items`) imported, its Project Exploration done."""
    path = dirs / "work" / "alpha"
    path.mkdir(parents=True)
    studio.pc.app = blocks_app(str(path), items)
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    code, proj = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(path)})
    assert code == 200 and proj["job"]["kind"] == "project"
    evs = studio.follow(a["id"], proj["job"]["id"])
    assert evs[-1]["type"] == "done" and evs[-1]["ok"], evs
    return a, proj


def test_importing_a_project_explores_it_read_only_into_its_project_profile(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    assert studio.pc.app.log == []                                   # read-only: nothing pressed, no menu fired
    prof = studio("GET", f"/api/apps/{a['id']}/projects/{proj['id']}/profile")[1]
    blocks = prof["entries"]["Data blocks"]
    assert blocks["value"] == ["DB1", "DB2"] and blocks["status"] == "seen"
    md = (Path(a["model_dir"]) / "projects" / "alpha" / "profile.md").read_text(encoding="utf-8")
    assert "DB1, DB2" in md
    # the profile is a cache beside the App Model: no App Model was made from it
    assert not (Path(a["model_dir"]) / "graph.json").exists()

    # exploring again replaces what the last Exploration saw
    set_blocks(studio.pc.app, ["DB1"])
    job = studio("POST", f"/api/apps/{a['id']}/projects/{proj['id']}/explore")[1]["job"]
    assert studio.follow(a["id"], job["id"])[-1]["ok"]
    prof = studio("GET", f"/api/apps/{a['id']}/projects/{proj['id']}/profile")[1]
    assert prof["entries"]["Data blocks"]["value"] == ["DB1"]


def test_the_form_shows_the_items_the_app_has_now_not_the_cached_ones(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    set_blocks(studio.pc.app, ["DB1", "DB3"])                        # the Project changed since it was explored
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": PICK})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"

    form = studio("POST", f"{url}/form", {"project": proj["id"]})[1]
    blocks = {p["name"]: p for p in form["params"]}["blocks"]
    assert (blocks["options"], blocks["options_from"]) == (["DB1", "DB3"], "live")
    assert {p["name"]: p for p in form["params"]}["mode"]["options_from"] == "script"
    assert studio.pc.app.log == []

    # validation uses the live items: DB2 is gone, DB3 is there
    bad = studio("POST", f"{url}/preview", {"project": proj["id"], "values": {"blocks": ["DB2"]}})[1]
    assert not bad["ok"] and "DB2" in bad["errors"]["blocks"]
    good = studio("POST", f"{url}/preview", {"project": proj["id"], "values": {"blocks": ["DB3"]}})[1]
    assert good["ok"], good
    code, refused = studio("POST", f"{url}/run", {"project": proj["id"], "values": {"blocks": ["DB2"]}})
    assert code == 400 and "DB2" in refused["errors"]["blocks"] and studio.pc.app.log == []


def test_only_a_studio_request_reads_the_running_app_for_the_form(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    set_blocks(studio.pc.app, ["DB1", "DB3"])
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": PICK})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    attached = []
    factory = studio.httpd.backend_factory
    studio.httpd.backend_factory = lambda app, script: attached.append(1) or factory(app, script)

    # a plain GET (any page could send one) never touches the app: the cached Project profile, said so
    form = studio("GET", f"{url}/form?project={proj['id']}")[1]
    blocks = {p["name"]: p for p in form["params"]}["blocks"]
    assert (blocks["options"], blocks["options_from"]) == (["DB1", "DB2"], "cache") and attached == []
    # the live read is a POST, so it needs the X-Studio header
    assert studio("POST", f"{url}/form", {"project": proj["id"]}, {"X-Studio": ""})[0] == 403 and attached == []
    form = studio("POST", f"{url}/form", {"project": proj["id"]})[1]
    assert {p["name"]: p for p in form["params"]}["blocks"]["options_from"] == "live" and attached


def test_with_the_app_not_running_the_form_uses_the_cached_profile_and_says_so(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    studio.pc.app = None
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": PICK})[1]["id"]
    form = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/form", {"project": proj["id"]})[1]
    blocks = {p["name"]: p for p in form["params"]}["blocks"]
    assert (blocks["options"], blocks["options_from"]) == (["DB1", "DB2"], "cache")
    assert "not running" in blocks["options_note"] and "alpha" in blocks["options_note"]


def test_items_that_cant_be_checked_stop_the_run_with_the_reason(studio, dirs):  # noqa: F811
    studio.pc.app = None                                                # not running, and no Project profile
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe"})[1]
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": PICK})[1]["id"]
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    form = studio("POST", f"{url}/form", {})[1]
    assert "not running" in {p["name"]: p for p in form["params"]}["blocks"]["options_note"]
    pre = studio("POST", f"{url}/preview", {"values": {"blocks": ["DB1"]}})[1]
    assert not pre["ok"] and "can't check" in pre["errors"]["blocks"] and "not running" in pre["errors"]["blocks"]
    code, refused = studio("POST", f"{url}/run", {"values": {"blocks": ["DB1"]}})
    assert code == 400 and "can't check" in refused["errors"]["blocks"]
    # nothing ticked: nothing to check
    assert studio("POST", f"{url}/preview", {"values": {"blocks": []}})[1]["ok"]


def test_another_project_open_reads_the_target_from_its_profile(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    other = dirs / "work" / "beta"
    other.mkdir()
    studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(other)})
    studio.pc.app = blocks_app(str(other), ["X1"])                     # beta is open, the form is for alpha
    sid = studio("POST", f"/api/apps/{a['id']}/scripts", {"script": PICK})[1]["id"]
    form = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/form", {"project": proj["id"]})[1]
    blocks = {p["name"]: p for p in form["params"]}["blocks"]
    assert (blocks["options"], blocks["options_from"]) == (["DB1", "DB2"], "cache")
    assert "beta" in blocks["options_note"]


def test_a_project_explored_while_another_is_open_reads_nothing(studio, dirs):  # noqa: F811
    a, proj = imported(studio, dirs)
    other = dirs / "work" / "beta"
    other.mkdir()
    job = studio("POST", f"/api/apps/{a['id']}/projects", {"path": str(other)})[1]["job"]
    done = studio.follow(a["id"], job["id"])[-1]
    assert not done["ok"] and "alpha" in done["line"]
    assert studio("GET", f"/api/apps/{a['id']}/projects/beta/profile")[1]["entries"] == {}
    assert json.loads((Path(a["model_dir"]) / "projects" / "alpha" / "profile.json").read_text())["entries"]
