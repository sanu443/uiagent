"""Script steps that used to miss in silence (ticket 06 of wait-for-the-app): the user's draft "Create hello.txt" runs
as it was written, a step that finds nothing names what is near, `${env.…}` folders are filled in or refused."""
import json
from pathlib import Path

import pytest

from uiagent import script as SC
from uiagent.model import Node

from .fakeapp import FakeApp, btn, dialog, edit

DRAFT = json.loads((Path(__file__).parents[1] / "fixtures" / "scripts" / "create-hello-txt.json").read_text(encoding="utf-8"))


def notepad(title="new 1 - Notepad++"):
    """Notepad++ with one tab: File > New and File > Save As..., whose Save gives the window the file's path."""
    def save(app, win, node, action, value):
        app.main.root.name = next(n.value for n in win.root.walk() if n.role == "edit") + " - Notepad++"
        app.close(win)

    def new(app):
        app.main.root.add(Node(role="tabitem", name="new 2"))

    def typed(app, win, node, action, value):
        app.main.root.add(Node(role="text", name="length : 11"))          # the status bar
    return FakeApp(main=("window", title, {"cls": "Notepad++"}, [("pane", "", {"cls": "Scintilla"})]),
                   menus={"File > New": new, "File > Save As...": "Save As"},
                   dialogs={"Save As": dialog("Save As", *edit("File name", "new 1"), btn("Save"))},
                   rules={("Save As", "Save"): save, ("Main", title.strip("*"), "type"): typed, ("Main", title, "type"): typed})


def last(events):
    return next(e for e in reversed(events) if e["type"] == "step")


@pytest.mark.parametrize("title", ["new 1 - Notepad++", "*new 6 - Notepad++ [Administrator]"])
def test_the_users_draft_runs_as_written(title, monkeypatch):
    monkeypatch.setenv("DOCUMENTS", r"D:\Docs")
    npp = notepad(title)
    events = list(SC.run(DRAFT, {}, npp))
    assert events[-1]["ok"], events
    assert [(e["action"], e["value"]) for e in npp.log if "action" in e] == [
        ("type", "Hello world"), ("set_value", r"D:\Docs\hello.txt"), ("invoke", None)]
    assert npp.t < 5                                          # no step waited out its timeout


def failure(step, **kw):
    ev = last(list(SC.run({"title": "t", "steps": [step]}, {}, notepad(), timeout=1, **kw)))
    assert not ev["ok"]
    return ev["found"]


@pytest.mark.parametrize("step", [
    {"do": "click", "target": 'window "new 1 - Notepad+"'},
    {"do": "wait", "target": 'window "new 1 - Notepad+"'},
    {"do": "expect", "target": 'window "new 1 - Notepad+"'},
    {"do": "expect", "target": 'window "new 1 - Notepad+"', "state": "enabled"},
    {"do": "read", "target": 'window "new 1 - Notepad+"', "as": "x"},
    {"do": "context_menu", "target": 'window "new 1 - Notepad+"', "value": "Copy"},
])
def test_a_step_whose_target_is_not_there_names_the_nearest(step):
    assert 'nearest: window "new 1 - Notepad++"' in failure(step)


def test_a_step_that_failed_on_a_literal_star_says_so():
    assert "`*`" in failure({"do": "click", "target": 'pane "*new*"'})
    assert "`*`" not in failure({"do": "click", "target": 'window "*old*"'})


def test_waiting_for_something_to_go_names_nothing():
    assert "nearest" not in failure({"do": "wait", "target": 'window "new 1 - Notepad++"', "state": "gone"})


# ------------------------------------------------------------------------------------------- folders
def steps(value, do="set_value"):
    return {"title": "t", "steps": [{"do": do, "target": "edit", "value": value}]}


def test_the_users_documents_folder_is_windows_own_answer_when_no_variable_says_otherwise(monkeypatch):
    monkeypatch.delenv("DOCUMENTS", raising=False)
    monkeypatch.setattr(SC, "_known_folder", lambda name: {"DOCUMENTS": r"E:\{My} Docs"}[name])
    assert SC.concrete(steps(r"${env.DOCUMENTS}\a.txt"))[0]["value"] == r"E:\{My} Docs\a.txt"
    assert SC.concrete(steps(r"${env.DOCUMENTS}\a.txt", "type"))[0]["value"] == r"E:\{{My}} Docs\a.txt"


def test_windows_tells_its_known_folders():
    assert Path(SC._known_folder("DESKTOP")).is_absolute()


def test_the_step_list_shows_the_folder_by_its_name_until_it_runs():
    s = steps(r"${env.TEMP}\a.txt")
    assert "{env.TEMP}" in SC.steps_text(s)[0] and "env" not in SC.steps_text(s, {})[0]


def test_another_environment_variable_is_refused_when_saved_and_never_typed(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "s3cret")
    s = steps("${env.GH_TOKEN}")
    with pytest.raises(ValueError, match="env.GH_TOKEN.*DOCUMENTS"):
        SC.normalize(s)
    npp = notepad()                                           # saved before this rule: it opens, and that step fails
    ev = last(list(SC.run({"title": "t", "steps": [{"do": "type", "target": "pane", "value": "${env.GH_TOKEN}"}]}, {}, npp)))
    assert not ev["ok"] and "env.GH_TOKEN" in ev["found"] and "s3cret" not in str(ev) and npp.log == []


def test_warnings_name_the_step_whose_star_is_no_wildcard():
    s = {"title": "t", "steps": [{"do": "click", "target": 'window "Save*" >> button "*Save*"'}],
         "postcondition": [{"target": 'text "*done*"'}, {"target": 'listitem "All files (*.*)"', "state": "gone"}]}
    w = SC.warnings(s)
    assert len(w) == 2 and w[0].startswith("step 1: ") and w[1].startswith("postcondition: ") and "name*=" in w[0]
    assert SC.warnings(DRAFT) == []
