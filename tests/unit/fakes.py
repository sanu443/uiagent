"""Build fake trees from a compact spec so pure logic is tested without a desktop."""
from uiagent.model import Node


def tree(spec, parent=None):
    """spec = (role, name, {attrs}, [children])"""
    role, name, *rest = spec
    attrs = rest[0] if rest else {}
    kids = rest[1] if len(rest) > 1 else []
    n = Node(role=role, name=name, **(attrs or {}))
    if parent is not None:
        parent.add(n)
    for k in kids or []:
        tree(k, n)
    return n


def app(*windows):
    root = Node(role="app", name="demo.exe")
    for w in windows:
        tree(w, root)
    for i, n in enumerate(root.descendants(), 1):
        n.ref = f"e{i}"
    root.ref = "app"
    return root


def wizard():
    return app(
        ("window", "Main", {"hwnd": 1}, [
            ("menubar", "Application", {"aid": "MenuBar"}, [
                ("menuitem", "File", {"expand": "collapsed", "patterns": ("expand",)}),
                ("menuitem", "Edit", {"expand": "collapsed", "patterns": ("expand",)}),
            ]),
            ("pane", "", {"aid": "4711"}, [
                ("tree", "", {}, [
                    ("treeitem", "src", {"patterns": ("select", "expand"), "expand": "collapsed"}),
                    ("treeitem", "test", {"patterns": ("select",)}),
                ]),
            ]),
            ("button", "OK", {"patterns": ("invoke",)}),
        ]),
        ("window", "New Project", {"hwnd": 2}, [
            ("pane", "", {}, [
                ("text", "Project name:"),
                ("edit", "", {"patterns": ("value",), "value": ""}),
                ("text", "Location:"),
                ("edit", "", {"patterns": ("value",), "value": "C:\\ws", "enabled": False}),
                ("checkbox", "Use default location", {"patterns": ("toggle",), "toggle": "on"}),
            ]),
            ("button", "&Next  ", {"patterns": ("invoke",), "enabled": False}),
            ("button", "Finish", {"patterns": ("invoke",), "enabled": False}),
            ("button", "Cancel", {"patterns": ("invoke",)}),
            ("button", "OK", {"patterns": ("invoke",), "aid": "okButton"}),
        ]),
    )
