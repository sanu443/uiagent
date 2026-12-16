"""Typed Parameters and named Parameter files, through the Studio HTTP API with the fake app and fake provider.

Ticket 06: the agent's Parameters are exactly the values the user named, typed (text, long text, checkbox, choice,
checklist, file/folder path) and tied to their control and screen; choices offer the options Exploration measured;
invalid values are refused by the API. Ticket 07: named sets of values per Script, Author sets with the Script,
Operator sets on the PC; per-run overrides are not saved.
"""
import json
import shutil
from pathlib import Path

import pytest

from .fakeprovider import FakeProvider
from .scriptapp import make_app, projects, ticked, typed
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import Studio, answer
from .test_studio_scripts import events

WIZ = 'window "New Project"'
# What the agent writes when the user says: "the project name and the template should change each time".
TWO = {
    "title": "Create a project", "group": "Projects",
    "params": [{"name": "name", "label": "Project name", "default": "Demo", "group": "Project"},
               {"name": "template", "label": "Template", "kind": "choice", "default": "Empty",
                "options": ["Empty", "Library"], "group": "Project"}],
    "steps": [{"do": "menu", "value": "File > New Project..."},
              {"do": "wait", "target": WIZ},
              {"do": "set_value", "target": f'{WIZ} >> edit[label="Name"]', "value": "${name}"},
              {"do": "set_value", "target": f'{WIZ} >> combobox[label="Template"]', "value": "${template}"},
              {"do": "click", "target": f'{WIZ} >> button "Finish"'},
              {"do": "wait", "target": WIZ, "state": "gone"}],
    "postcondition": [{"target": 'treeitem "${name}"', "state": "exists"}],
}
# The same Script grown later in a chat: a checkbox, a checklist of modules and a folder path.
MORE = dict(TWO, params=TWO["params"] + [
    {"name": "sample", "label": "Add sample code", "kind": "checkbox", "default": False, "group": "Options"},
    {"name": "modules", "label": "Modules", "kind": "checklist", "options": ["Core", "UI", "Tests"],
     "default": ["Core"], "group": "Options"},
    {"name": "where", "label": "Location", "kind": "folder", "required": False, "group": "Options"}],
    steps=TWO["steps"][:4] + [
        {"do": "check", "target": f'{WIZ} >> checkbox "Add sample code"', "value": "${sample}"},
        {"do": "check", "target": f'{WIZ} >> checkbox "${{modules}}"', "each": "modules"}] + TWO["steps"][4:])


class Run(Studio):
    """Studio with the fake provider and the fake app (each run gets a fresh one, kept in `apps`)."""

    def __init__(self, fake):
        self.apps = []
        super().__init__(fake)

    def restart(self):
        super().restart()
        self.httpd.backend_factory = self._backend

    def _backend(self, app, script):
        self.apps.append(make_app())
        return self.apps[-1]


@pytest.fixture
def studio(dirs):  # noqa: F811
    s = Run(FakeProvider())
    yield s
    s.httpd.shutdown()


def authored(studio, script=TWO):
    """An app and a Script the agent wrote in a New script chat: (app, script id, chat id)."""
    a = studio("POST", "/api/apps", {"name": "Fake", "exe": r"C:\fake\fake.exe", "process": "fake.exe"})[1]
    studio.fake.turns.append(answer(script))
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    evs = studio.say(a["id"], chat["id"], "Make a project; the name and the template change each time")
    return a, [e for e in evs if e["type"] == "script"][0]["id"], chat["id"]


def measured(a, fields):
    """Exploration's App Model for the New Project screen: the fields the Required-field probe measured."""
    root = Path(a["model_dir"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "graph.json").write_text(json.dumps({"states": {"new-project": {
        "title": "New Project", "status": "described", "fields": fields}}, "transitions": [], "frontier": {}}))


# ------------------------------------------------------------------------------------------- ticket 06

def test_the_agent_naming_two_values_gives_exactly_two_typed_parameters_tied_to_their_controls(studio):
    a, sid, _ = authored(studio)
    code, form = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/form")
    assert code == 200
    got = [(p["name"], p["kind"], p["target"], p["screen"], p["group"]) for p in form["params"]]
    assert got == [("name", "text", f'{WIZ} >> edit[label="Name"]', "New Project", "Project"),
                   ("template", "choice", f'{WIZ} >> combobox[label="Template"]', "New Project", "Project")]
    assert form["groups"] == ["Project"] and form["values"] == {"name": "Demo", "template": "Empty"}
    # the brief tells the agent to make Parameters only of the values the user named, typed and tied to controls
    brief = studio.fake.conversations[0].system
    assert "exactly the values the user said should change" in brief and '"kind"' in brief and "checklist" in brief


def test_invalid_choice_empty_required_field_or_missing_path_is_refused_and_nothing_runs(studio, tmp_path):
    a, sid, chat = authored(studio, MORE)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    bad = {"name": "  ", "template": "Huge", "modules": ["Core", "Gone"], "where": str(tmp_path / "missing")}
    code, pre = studio("POST", f"{url}/preview", {"values": bad})
    assert code == 200 and pre["ok"] is False
    assert set(pre["errors"]) == {"name", "template", "modules", "where"}
    assert "required" in pre["errors"]["name"] and "Empty, Library" in pre["errors"]["template"]
    assert "Gone" in pre["errors"]["modules"] and "missing" in pre["errors"]["where"]
    code, r = studio("POST", f"{url}/run", {"values": bad})
    assert code == 400 and set(r["errors"]) == set(pre["errors"]) and studio.apps == []   # no app was touched

    good = {"name": "Alpha", "template": "Library", "modules": ["Core", "Tests"], "where": str(tmp_path)}
    assert studio("POST", f"{url}/preview", {"values": good})[1]["errors"] == {}
    code, stream = studio("POST", f"{url}/run", {"values": {**good, "sample": "true"}})
    assert code == 200 and events(stream)[-1]["ok"] is True
    app = studio.apps[-1]
    assert projects(app) == ["Alpha"] and typed(app) == {"Name": "Alpha", "Template": "Library"}
    assert ticked(app) == ["Add sample code", "Core", "Tests"]                # checkbox + one tick per item


def test_a_checkbox_value_that_is_neither_true_nor_false_is_refused(studio):
    """Found by the black-box suite (http-api ticket 05): `wrap=maybe` ran as false; only the command refused it."""
    a, sid, _ = authored(studio, MORE)
    url = f"/api/apps/{a['id']}/scripts/{sid}"
    for wrong in ("maybe", 2, ["true"]):
        code, pre = studio("POST", f"{url}/preview", {"values": {"sample": wrong}})
        assert code == 200 and pre["ok"] is False and "true or false" in pre["errors"]["sample"], (wrong, pre)
    for right in (True, False, "true", "No", "", None):
        assert "sample" not in studio("POST", f"{url}/preview", {"values": {"sample": right}})[1]["errors"], right
    code, r = studio("POST", f"{url}/run", {"values": {"sample": "maybe"}})
    assert code == 400 and "sample" in r["errors"] and studio.apps == []


def test_a_choice_offers_the_values_exploration_measured_and_required_comes_from_the_probe(studio):
    a, sid, _ = authored(studio)
    measured(a, {"Template": {"required": True, "source": "measured", "accepted": ["Empty", "Plugin"], "rejected": []},
                 "Name": {"required": False, "source": "measured", "accepted": ["x"], "rejected": []}})
    form = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/form")[1]
    by = {p["name"]: p for p in form["params"]}
    assert (by["template"]["options"], by["template"]["options_from"]) == (["Empty", "Plugin"], "measured")
    assert by["name"]["required"] is False and "options" not in by["name"]     # measured: Name may stay empty
    url = f"/api/apps/{a['id']}/scripts/{sid}/preview"
    assert "template" in studio("POST", url, {"values": {"template": "Library"}})[1]["errors"]
    assert studio("POST", url, {"values": {"template": "Plugin", "name": ""}})[1]["errors"] == {}


def test_a_parameter_can_be_added_later_through_a_chat_as_a_new_revision(studio):
    a, sid, chat = authored(studio)
    studio.fake.turns.append(answer(MORE, "I added a checkbox, the modules and the location."))
    evs = studio.say(a["id"], chat, "Also let me tick sample code, pick modules and choose the folder")
    [made] = [e for e in evs if e["type"] == "script"]
    assert (made["id"], made["revision"], made["created"]) == (sid, 2, False)
    form = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/form")[1]
    assert [(p["name"], p["kind"]) for p in form["params"]] == [
        ("name", "text"), ("template", "choice"), ("sample", "checkbox"), ("modules", "checklist"),
        ("where", "folder")]
    assert form["groups"] == ["Project", "Options"]
    assert form["values"]["sample"] is False and form["values"]["modules"] == ["Core"]
    first = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/revisions/1")[1]
    assert [p["name"] for p in first["script"]["params"]] == ["name", "template"]   # revision 1 is unchanged
    steps = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}")[1]["steps_text"]
    assert "Tick {modules} (for each ticked {modules})" in steps


# ------------------------------------------------------------------------------------------- ticket 07

def ran_with(studio, a, sid, body):
    code, stream = studio("POST", f"/api/apps/{a['id']}/scripts/{sid}/run", body)
    assert code == 200, stream
    return typed(studio.apps[-1])["Name"]


def test_named_sets_create_pick_rename_delete_and_the_default_is_used_when_none_is_chosen(studio):
    a, sid, _ = authored(studio)
    url = f"/api/apps/{a['id']}/scripts/{sid}/sets"
    assert studio("GET", url)[1]["sets"] == [] and ran_with(studio, a, sid, {}) == "Demo"   # no set: defaults

    code, ecu = studio("POST", url, {"scope": "author", "name": "ECU A", "values": {"name": "EcuA"}})
    assert code == 200 and (ecu["id"], ecu["values"], ecu["default"]) == ("ecu-a", {"name": "EcuA"}, False)
    nightly = studio("POST", url, {"scope": "author", "name": "Nightly", "values": {"name": "Night"},
                                   "default": True})[1]
    assert nightly["default"] is True
    assert ran_with(studio, a, sid, {}) == "Night"                                # the default set
    assert ran_with(studio, a, sid, {"set": "author/ecu-a"}) == "EcuA"           # a picked set
    form = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/form?set=author/ecu-a")[1]
    assert form["set"] == "author/ecu-a" and form["values"]["name"] == "EcuA"

    renamed = studio("POST", f"{url}/author/ecu-a", {"name": "ECU A (bench)"})[1]
    assert (renamed["id"], renamed["name"], renamed["values"]) == ("ecu-a", "ECU A (bench)", {"name": "EcuA"})
    assert studio("DELETE", f"{url}/author/nightly")[0] == 200
    assert [(s["name"], s["default"]) for s in studio("GET", url)[1]["sets"]] == [("ECU A (bench)", False)]
    assert ran_with(studio, a, sid, {}) == "Demo"                                 # the default is gone
    assert studio("DELETE", f"{url}/author/nightly")[0] == 404
    assert studio("POST", url, {"scope": "nobody", "name": "x"})[0] == 400


def test_a_parameter_file_with_an_unknown_name_or_a_wrong_checkbox_is_refused_and_nothing_saved(studio):
    """Found by http-api ticket 05: `POST .../sets` dropped unknown names and kept a checkbox's "maybe" (refused only
    when the file was used); `params create` checked both. Now the route refuses with 400 naming it."""
    a, sid, _ = authored(studio, MORE)
    url = f"/api/apps/{a['id']}/scripts/{sid}/sets"
    code, r = studio("POST", url, {"scope": "author", "name": "Junk", "values": {"name": "EcuA", "junk": 1}})
    assert code == 400 and "junk" in r["error"], r
    code, r = studio("POST", url, {"scope": "operator", "name": "Maybe", "values": {"sample": "maybe"}})
    assert code == 400 and "sample" in r["error"] and "true or false" in r["error"], r
    assert studio("GET", url)[1]["sets"] == []                                   # nothing was saved
    ok = studio("POST", url, {"scope": "author", "name": "Fine", "values": {"name": "EcuA", "sample": "yes"}})[1]
    code, r = studio("POST", f"{url}/author/{ok['id']}", {"values": {"gone": 2}})
    assert code == 400 and "gone" in r["error"]
    assert studio("GET", url)[1]["sets"][0]["values"] == {"name": "EcuA", "sample": "yes"}   # unchanged


def test_a_per_run_override_does_not_change_any_set(studio):
    a, sid, _ = authored(studio)
    url = f"/api/apps/{a['id']}/scripts/{sid}/sets"
    studio("POST", url, {"scope": "author", "name": "Bench", "values": {"name": "Bench"}, "default": True})
    before = studio("GET", url)[1]["sets"]
    assert ran_with(studio, a, sid, {"set": "author/bench", "values": {"name": "OneOff"}}) == "OneOff"
    assert studio("GET", url)[1]["sets"] == before
    run = studio("GET", f"/api/apps/{a['id']}/scripts/{sid}/runs")[1]["runs"][0]
    assert run["values"]["name"] == "OneOff" and run["set"] == "author/bench"


def test_operator_sets_live_on_the_pc_and_survive_republish_and_reimport(studio):
    a, sid, chat = authored(studio)
    base = f"/api/apps/{a['id']}/scripts/{sid}"
    studio("POST", f"{base}/sets", {"scope": "author", "name": "Shipped", "values": {"name": "Ship"},
                                    "default": True})
    studio("POST", f"{base}/publish", {})
    mine = studio("POST", f"{base}/sets", {"scope": "operator", "name": "My bench", "values": {"name": "Mine"},
                                           "default": True})[1]
    assert mine["default"] is True                       # the Operator's default on this PC wins over the Author's
    assert ran_with(studio, a, sid, {"published": True}) == "Mine"
    assert not list(Path(a["model_dir"]).rglob("my-bench.json"))           # not in the App Model (not shipped)

    studio.fake.turns.append(answer(dict(TWO, title="Create a project v2")))
    studio.say(a["id"], chat, "Rename it")                                  # a new revision, published again
    studio("POST", f"{base}/publish", {})
    shutil.rmtree(Path(a["model_dir"]) / "scripts" / sid)                   # as an import replacing the Script
    studio.fake.turns.append(answer(TWO))
    again = studio("POST", f"/api/apps/{a['id']}/chats", {})[1]
    assert [e for e in studio.say(a["id"], again["id"], "Make it again") if e["type"] == "script"][0]["id"] == sid
    sets = studio("GET", f"{base}/sets")[1]["sets"]
    assert [(s["scope"], s["name"], s["values"], s["default"]) for s in sets] == [
        ("operator", "My bench", {"name": "Mine"}, True)]
