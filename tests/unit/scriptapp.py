"""The fake app the Script tests run on: File > New Project... opens a dialog with a Name field, a Template
combo box, an "Add sample code" checkbox, one checkbox per module (Core, UI, Tests) and Finish; Finish adds the
project to the main window's tree. Edit > Delete... opens "Delete Resources" (a "Delete project contents on
disk" checkbox and OK, which empties the tree): the dangerous dialog of the run-controller tests.

Also a Backend factory for generated Scripts run from a terminal:
`UIAGENT_SCRIPT_BACKEND=tests.unit.scriptapp:backend` (see `uiagent.script.backend_for`).
"""
from uiagent.model import Node

from .fakeapp import FakeApp, btn, dialog, edit, main_window


def finish(app, win, node, action, value):
    name = next(n.value for n in win.root.walk() if n.role == "edit")
    tree = next(n for n in app.main.root.walk() if n.role == "tree")
    tree.add(Node(role="treeitem", name=name, patterns=("select",)))
    app.close(win)


def toggle(app, win, node, action, value):
    node.toggle = "off" if node.toggle == "on" else "on"


def delete_all(app, win, node, action, value):
    next(n for n in app.main.root.walk() if n.role == "tree").children.clear()
    app.close(win)


MODULES = ("Core", "UI", "Tests")
TOGGLES = ("Add sample code",) + MODULES


def box(name):
    return ("checkbox", name, {"patterns": ("toggle",), "toggle": "off"})


def make_app() -> FakeApp:
    return FakeApp(main=main_window(("tree", "Projects", {})),
                   menus={"File > New Project...": "New Project", "Edit > Delete...": "Delete Resources"},
                   dialogs={"New Project": dialog("New Project", *edit("Name"), ("text", "Template:"),
                                                  ("combobox", "", {"patterns": ("value",), "value": ""}),
                                                  *[box(n) for n in TOGGLES], btn("Finish")),
                            "Delete Resources": dialog("Delete Resources", box("Delete project contents on disk"),
                                                       btn("OK"))},
                   rules={("New Project", "Finish"): finish, ("Delete Resources", "OK"): delete_all,
                          ("Delete Resources", "Delete project contents on disk"): toggle,
                          **{("New Project", n): toggle for n in TOGGLES}})


def ticked(app: FakeApp) -> list:
    """Checkboxes the run turned on, in the order it ticked them."""
    return [e["target"] for e in app.log if e.get("role") == "checkbox"]


def typed(app: FakeApp) -> dict:
    """What the run typed, by control label."""
    return {e["target"]: e["value"] for e in app.log if e.get("action") == "set_value"}


def projects(app: FakeApp) -> list:
    tree = next(n for n in app.main.root.walk() if n.role == "tree")
    return [n.name for n in tree.children]


def backend(script: dict) -> FakeApp:
    return make_app()
