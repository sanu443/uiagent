"""No command, tool or failure message prints the value of a password field (`snapshot`: test_model.py, `tree`:
test_tree.py)."""
import json

from uiagent import script as SC
from uiagent.session import Session

from .fakes import app

SECRET = "hunter2"


def session(monkeypatch):
    root = app(("window", "Sign in", {}, [
        ("edit", "Password", {"password": True, "value": SECRET, "patterns": ("value",), "aid": "pw"}),
        ("edit", "User", {"value": "ann", "patterns": ("value",)})]))
    s = Session(learn=False)
    s.pid = 1
    monkeypatch.setattr(s, "snap", lambda: root)
    return s, root


def test_find_describe_and_read(monkeypatch):
    s, _ = session(monkeypatch)
    said = [s.find("edit#pw"), s.describe("edit#pw"), s.read("edit#pw")]
    assert SECRET not in json.dumps(said)
    assert said[0][0]["value"] is None and "password" in said[0][0]["states"] and "password" in said[2]
    assert s.read('edit "User"') == "ann" and s.find('edit "User"')[0]["value"] == "ann"


def test_a_check_compares_it_but_never_says_it(monkeypatch):
    s, root = session(monkeypatch)
    assert s.check({"target": "edit#pw", "value": SECRET}, root)[0]
    for key in ("value", "value_contains", "value_matches", "text_contains"):
        ok, said = s.check({"target": "edit#pw", key: "other"}, root)
        assert not ok and SECRET not in said
    field = root.children[0].children[0]
    assert SC._state_of([field], {"target": "x", "value": SECRET}) is None
    for key in ("value", "text_contains"):
        assert SECRET not in SC._state_of([field], {"target": "x", key: "other"})
