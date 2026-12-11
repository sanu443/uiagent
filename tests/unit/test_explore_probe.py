"""Required-field probe. Ticket 08."""
import json

from uiagent.explore import explore

from .fakeapp import FakeApp, btn, dialog, edit, enables, label, main_window
from .stubagent import StubAgent

ERROR = "Name must not contain '/'"


def no_slash(app, win, node, action, value):
    """Field "Name": a '/' shows an error text and disables Finish; empty also disables Finish."""
    body = win.root
    body.children = [c for c in body.children if not (c.role == "text" and c.name == ERROR)]
    bad = "/" in (value or "")
    if bad:
        from uiagent.model import Node
        body.add(Node(role="text", name=ERROR))
    for n in body.walk():
        if label(n) == "Finish":
            n.enabled = bool(value) and not bad


def form_app():
    form = dialog("New Thing", *edit("Name"), *edit("Comment"), *edit("Folder", "C:\\ws"),
                  btn("Next >", enabled=False), btn("Finish", enabled=False))
    return FakeApp(main=main_window(), menus={"File > New Thing...": "New Thing"},
                   dialogs={"New Thing": form},
                   rules={("New Thing", "Name"): lambda a, w, n, act, v: (enables("Next >")(a, w, n, act, v),
                                                                          no_slash(a, w, n, act, v))})


def card(tmp_path):
    return next(tmp_path.joinpath("fake", "screens").glob("*.md")).read_text(encoding="utf-8")


def fields(tmp_path):
    g = json.loads(tmp_path.joinpath("fake", "graph.json").read_text(encoding="utf-8"))
    st = next(s for s in g["states"].values() if s["title"] == "New Thing" and s.get("fields"))
    return st["fields"]


def test_probe_marks_the_field_that_enables_next_as_required(tmp_path):
    explore("fake", form_app(), agent=StubAgent(), models=tmp_path)
    f = fields(tmp_path)
    assert f["Name"]["required"] is True
    assert f["Comment"]["required"] is False and f["Folder"]["required"] is False
    c = card(tmp_path)
    assert "| Name | the Name | yes |" in c and "| Comment | the Comment | no |" in c


def test_probe_records_rejected_values_with_their_error_text(tmp_path):
    explore("fake", form_app(), models=tmp_path)
    f = fields(tmp_path)
    assert any(r["error"] == ERROR and "/" in r["value"] for r in f["Name"]["rejected"])
    assert "uiagent1" in f["Name"]["accepted"]
    assert ERROR in card(tmp_path)


def test_probe_never_presses_ok_finish_apply_and_cancels_after(tmp_path):
    app = form_app()
    explore("fake", app, models=tmp_path)
    pressed = {e["target"] for e in app.log if e.get("action") == "invoke"}
    assert not pressed & {"OK", "Finish", "Apply"}
    assert app.open_names() == ["Main"]


def test_required_flags_are_marked_measured_apart_from_prose(tmp_path):
    explore("fake", form_app(), agent=StubAgent(), models=tmp_path)
    assert fields(tmp_path)["Name"]["source"] == "measured"
    k = tmp_path.joinpath("fake", "knowledge.json").read_text(encoding="utf-8")
    assert '"required"' not in k                     # prose store holds no measured flags


def test_probe_works_without_an_agent(tmp_path):
    rep = explore("fake", form_app(), models=tmp_path)
    assert fields(tmp_path)["Name"]["required"] is True
    assert rep["forms_probed"] == 1
    assert "| Name | — | yes |" in card(tmp_path)


def test_an_input_that_refuses_a_value_ends_that_form_probe_not_the_run(tmp_path):
    app = form_app()

    def refuse(a, w, n, act, v):
        if act == "set_value" and v in ("bad/name?", "has space"):
            raise RuntimeError("InvalidOperationException: Unsupported Pattern.")
    app.rules[("New Thing", "Comment")] = refuse
    rep = explore("fake", app, agent=StubAgent(), models=tmp_path)
    assert rep["stuck"] is None and rep["stopped"] is None
    assert any("Unsupported Pattern" in s["why"] for s in rep["skipped"])
    assert [w.name for w in app.snapshot().children] == ["Main"]      # the form was dismissed


def test_probe_still_runs_when_the_frontier_stopped_on_the_action_budget(tmp_path):
    """Eclipse run (script-authoring ticket 02): every bounded run ends on "budget: actions", and the
    probe was skipped each time. The action budget counts Frontier actions; it doesn't cancel the probe."""
    from uiagent.explore import Budget
    rep = explore("fake", form_app(), models=tmp_path, budget=Budget(actions=1))
    assert rep["stopped"] == "budget: actions"
    assert rep["forms_probed"] == 1
    assert fields(tmp_path)["Name"]["required"] is True
