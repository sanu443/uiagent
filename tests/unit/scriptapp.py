"""The fake app the Script tests run on: File > New Project... opens a dialog with a Name field and Finish,
Finish adds the project to the main window's tree.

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


def make_app() -> FakeApp:
    return FakeApp(main=main_window(("tree", "Projects", {})),
                   menus={"File > New Project...": "New Project"},
                   dialogs={"New Project": dialog("New Project", *edit("Name"), btn("Finish"))},
                   rules={("New Project", "Finish"): finish})


def projects(app: FakeApp) -> list:
    tree = next(n for n in app.main.root.walk() if n.role == "tree")
    return [n.name for n in tree.children]


def backend(script: dict) -> FakeApp:
    return make_app()
