"""Between two actions a Script waits until the app reacted to the first one (wait-for-the-app ticket 05), on an app that
reacts late on a fake clock (`fakeapp.LateApp`). A read takes 0.05 fake seconds, an action 0.1, the limit is 2 s."""
import pytest

from uiagent import script
from uiagent.model import Node

from .fakeapp import LateApp, btn, dialog, edit, main_window, page
from .test_script_wakes import READ, TICK, run

ACT = 0.1


def wizard(n):
    return main_window(("text", f"Page {n}"), *edit("Answer", "default"), btn("Next"), btn("Nothing"))


def make_app(late=1.5):
    """A wizard whose Next turns the page `late` seconds after the press, with the same field on both pages."""
    app = LateApp(main=wizard(1), menus={"File > New": None, "File > Open...": "Open"}, dialogs={"Open": dialog("Open", btn("OK"))})
    app.pages = []

    def turn(a):
        a.pages.append(next(n.value for n in a.main.root.walk() if n.role == "edit"))
        page(wizard(2))(a, a.main, None, None, None)
    app.rules[("Main", "Next")] = lambda a, *_: a.later(late, turn)
    app.rules[("Main", "Nothing")] = lambda *_: None
    return app


FILL = {"do": "set_value", "target": 'edit[label="Answer"]'}
NEXT, NOTHING = {"do": "click", "target": 'button "Next"'}, {"do": "click", "target": 'button "Nothing"'}


def passed(evs):
    assert all(e["ok"] for e in evs), evs
    return evs


def unseen(evs):
    return [e["index"] for e in evs if e.get("no_reaction")]


def test_the_second_pages_value_is_not_written_into_the_first_page():
    app = make_app()
    evs = passed(run(app, {**FILL, "value": "first"}, NEXT, {**FILL, "value": "second"}))
    assert app.pages == ["first"]
    assert next(n.value for n in app.main.root.walk() if n.role == "edit") == "second"
    assert unseen(evs) == [] and len(app.fired()) == 3


def test_the_run_goes_on_at_the_first_visible_change():
    app = make_app(late=0.6)
    passed(run(app, NEXT, NOTHING, timeout=5))
    second = app.t - ACT - 0.25                         # the last click: nothing follows, only the old pause
    assert 0.6 < second <= READ + ACT + 0.6 + 0.25 + 3 * READ


def test_an_action_without_a_reaction_passes_after_the_limit_and_is_marked():
    app = make_app()
    evs = passed(run(app, NOTHING, {**FILL, "value": "x"}))
    assert unseen(evs) == [0] and "no visible change" in evs[0]["note"] and "2 s" in evs[0]["note"]
    assert 2 <= evs[0]["seconds"] + app.t <= 2 + 1.2 and app.fired() == ["Nothing", "Answer"]


def test_a_changed_window_list_is_a_reaction_without_a_read():
    app = make_app()
    app.rules[("Main", "Nothing")] = lambda a, *_: a.later(0.05, lambda a: a.open("Open"))
    evs = passed(run(app, NOTHING, {"do": "click", "target": 'window "Open" >> button "OK"', "expect": [{"target": "window"}]}))
    assert unseen(evs) == []
    assert app.snapshots == 3                           # each click's target, and the expect


def test_the_read_that_shows_the_reaction_is_the_next_steps_read():
    app = make_app(late=0)
    passed(run(app, NEXT, {**FILL, "value": "second", "expect": [{"target": 'edit[label="Answer"]', "value": "second"}]}))
    assert app.snapshots == 1 + 1 + 1                   # Next's target; the new page; the written value


@pytest.mark.parametrize("steps", [
    [{**NOTHING, "expect": [{"target": 'button "Next"'}]}, {**NOTHING, "expect": [{"target": 'button "Next"'}]}],
    [NOTHING, {"do": "wait", "target": 'button "Next"'}, NOTHING, {"do": "expect", "target": 'button "Next"'}]],
    ids=["its own expect", "a wait or expect next"])
def test_the_authors_own_check_decides_instead(steps):
    app = make_app()
    evs = passed(run(app, *steps))
    assert unseen(evs) == [] and app.t <= 2 * (ACT + 0.25 + 2 * READ)


def test_a_postcondition_decides_after_the_last_action():
    app = make_app()
    evs = [e for e in script.run({"title": "t", "steps": [NOTHING], "postcondition": [{"target": 'button "Next"'}]}, {}, app)]
    assert evs[-1]["ok"] and unseen(evs[1:-1]) == [] and app.t <= ACT + 0.25 + 2 * READ + TICK


@pytest.mark.parametrize("step", [{**FILL, "value": "default"}, {"do": "select", "target": 'tabitem "One"'},
                                  {"do": "expand", "target": 'treeitem "Root"'}], ids=lambda s: s["do"])
def test_an_action_that_cannot_change_anything_costs_no_limit(step):
    app = make_app()
    app.main.root.add(Node(role="tabitem", name="One", patterns=("select",), selected=True))
    app.main.root.add(Node(role="treeitem", name="Root", patterns=("expand",), expand="expanded"))
    evs = passed(run(app, step, {**NEXT, "expect": [{"target": 'text "Page 2"'}]}))
    assert unseen(evs) == [] and app.t <= 1.5 + 1.2


def test_a_write_that_shows_is_a_reaction():
    app = make_app()
    evs = passed(run(app, {**FILL, "value": "x"}, {**NOTHING, "expect": [{"target": "edit"}]}))
    assert unseen(evs) == [] and app.t <= 2 * (READ + ACT + 0.25) + 2 * READ


def test_typed_text_has_arrived_before_the_next_action():
    """Posted characters arrive one after the other: the first one already changes the control and the window's title."""
    app = make_app()

    def letters(a, win, node, action, value):
        def put(k):
            def one(a):
                node.value = value[:k]
                a.main.root.name = "Main *"
                if k < len(value):
                    a.later(0.06, put(k + 1))
            return one
        a.later(0.06, put(1))
    app.rules[("Main", "Answer", "type")] = letters
    seen = []
    app.rules[("Main", "Nothing")] = lambda a, *_: seen.append(next(n.value for n in a.main.root.walk() if n.role == "edit"))
    evs = passed(run(app, {"do": "type", "target": 'edit[label="Answer"]', "value": "hello world"},
                     {**NOTHING, "expect": [{"target": "edit"}]}))
    assert seen == ["hello world"] and unseen(evs) == []


def test_typing_into_a_password_field_is_not_marked():
    app = make_app()
    next(n for n in app.main.root.walk() if n.role == "edit").password = True
    evs = passed(run(app, {"do": "type", "target": 'edit[label="Answer"]', "value": "geheim"},
                     {**NOTHING, "expect": [{"target": "edit"}]}))
    assert unseen(evs) == [] and app.t < 1


def test_a_menu_steps_reaction_is_seen_in_the_tree_too():
    app = make_app()
    app.menus["File > New"] = lambda a: a.later(0.5, lambda a: a.main.root.add(Node(role="tabitem", name="new 2")))
    evs = passed(run(app, {"do": "menu", "value": "File > New"}, {**NOTHING, "expect": [{"target": "edit"}]}))
    assert unseen(evs) == [] and 0.5 < app.t <= 2


def test_what_enables_a_menu_item_is_not_taken_for_its_reaction():
    app = make_app()
    app.disabled_menus.add("File > New")

    def enable(a):
        a.disabled_menus.clear()
        a.main.root.add(Node(role="text", name="loaded"))
    app.later(1.0, enable)
    evs = passed(run(app, {"do": "menu", "value": "File > New"}, {**NOTHING, "expect": [{"target": "edit"}]}))
    assert unseen(evs) == [0]


def test_only_the_focus_moving_is_no_reaction():
    """A press moves the focus to the button at once; the page turns later."""
    app = make_app()
    real = app.rules[("Main", "Next")]

    def press(a, win, node, action, value):
        node.focused = True
        real(a, win, node, action, value)
    app.rules[("Main", "Next")] = press
    passed(run(app, NEXT, {**FILL, "value": "second"}))
    assert app.pages == ["default"]


def test_a_cancel_ends_the_wait_for_a_reaction_and_nothing_more_is_sent():
    app = make_app()
    evs = run(app, NOTHING, NEXT, stop=lambda: app.t > 0.8)
    assert evs[-1]["found"] == "cancelled" and app.fired() == ["Nothing"] and app.t <= 0.8 + READ + 2 * TICK


def test_an_app_that_stops_answering_is_left_to_the_next_step():
    app = make_app()

    def work(a, *_):
        a.answers = False
        a.later(5, lambda a: setattr(a, "answers", True))
    app.rules[("Main", "Nothing")] = work
    evs = passed(run(app, NOTHING, {**NEXT, "expect": [{"target": 'text "Page 2"'}]}))
    assert unseen(evs) == []


def typing(app, title="Main *", shows=True):
    """`type` into the field arrives at once, changes the window's title, and the field tells its text (or not)."""
    field = next(n for n in app.main.root.walk() if n.role == "edit")
    field.value = "" if shows else None

    def put(a, win, node, action, value):
        a.main.root.name = title
        node.value = value if shows else None
    app.rules[("Main", "Answer", "type")] = put
    return {"do": "type", "target": 'edit[label="Answer"]', "value": "hello"}


def test_typed_text_that_can_be_read_back_needs_no_pause():
    app = make_app()
    evs = passed(run(app, typing(app), {**NOTHING, "expect": [{"target": "edit"}]}))
    assert unseen(evs) == [] and app.snapshots == 3 and app.t <= READ + ACT + 0.1 + READ + ACT + 0.25 + READ + TICK


def test_a_menu_command_cannot_overtake_typed_text_but_a_click_can():
    """Both are posted to the app's queue; a click through UI Automation is not, so it waits the old pause."""
    for step, pause in (({"do": "menu", "value": "File > New"}, 0.0), (NOTHING, 0.25)):
        app = make_app()
        sent = []
        app.menus["File > New"] = lambda a: sent.append(a.t)
        app.rules[("Main", "Nothing")] = lambda a, *_: sent.append(a.t)
        passed(run(app, typing(app, shows=False), step))
        assert sent[0] - (READ + ACT) - ACT - (READ if step is NOTHING else 0) == pytest.approx(pause, abs=TICK)


def test_a_window_that_opens_late_is_still_read_alone_after_an_action():
    """The wait that follows gives the window as long to be listed as the pause and the wait did before."""
    app = make_app()
    app.rules[("Main", "Nothing")] = lambda a, *_: a.later(0.35, lambda a: a.open("Open"))
    passed(run(app, NOTHING, {"do": "wait", "target": 'window "Open"'}))
    assert app.snapshots == 2


def test_on_an_app_that_is_slow_to_read_the_first_read_does_not_come_too_early():
    """Excel: a read takes over a second, and the ribbon changes 0.2 s after the press; one begun before that is wasted."""
    app = make_app(late=0.2)
    real = app.snapshot

    def slow():
        tree = real()
        app.t += 1.0
        return tree
    app.snapshot = slow
    passed(run(app, NEXT, {**NOTHING, "expect": [{"target": "edit"}]}))
    assert app.snapshots == 3


def held_app(monkeypatch):
    """Its set_value is read back by the Backend, as a file dialog's name is ("held")."""
    app = make_app()
    act = app.act
    monkeypatch.setattr(app, "act", lambda n, a, v=None: act(n, a, v) or ("held" if a == "set_value" else None))
    app.reads = 0
    snap = app.snapshot
    monkeypatch.setattr(app, "snapshot", lambda: setattr(app, "reads", app.reads + 1) or snap())
    return app


def test_after_a_value_that_was_read_back_the_next_action_uses_the_same_tree(monkeypatch):
    app = held_app(monkeypatch)
    passed(run(app, {**FILL, "value": "first"}, NOTHING))
    assert app.reads == 1


@pytest.mark.parametrize("then", [{"do": "expect", "target": 'edit[label="Answer"]', "value": "default"},
                                  {"do": "wait", "target": 'edit[label="Answer"]', "value": "default", "timeout": 1}])
def test_a_check_after_it_never_passes_on_the_tree_from_before(monkeypatch, then):
    app = held_app(monkeypatch)
    assert not all(e["ok"] for e in run(app, {**FILL, "value": "first"}, then, timeout=1))


def test_a_read_after_it_reads_the_new_value(monkeypatch):
    app = held_app(monkeypatch)
    evs = passed(run(app, {**FILL, "value": "first"}, {"do": "read", "target": 'edit[label="Answer"]', "as": "x"}))
    assert [e["output"] for e in evs if "output" in e] == [{"x": "first"}]


# ------------------------------------------------------------------ found by the code review
def test_the_name_that_was_read_back_is_not_taken_for_the_next_actions_reaction(monkeypatch):
    """The tree from before the write serves the next action's search, never its comparison."""
    app = held_app(monkeypatch)
    passed(run(app, {**FILL, "value": "first"}, NEXT, {**FILL, "value": "second"}))
    assert app.pages == ["first"]
    app = held_app(monkeypatch)
    assert unseen(passed(run(app, {**FILL, "value": "first"}, NOTHING, {**NOTHING, "expect": [{"target": "edit"}]}))) == [1]


def test_a_message_click_that_does_nothing_fails_also_after_a_name_that_was_read_back(monkeypatch):
    app = held_app(monkeypatch)
    act = app.act
    app.click = lambda n, shown=None: act(n, "invoke") or "message:click"
    evs = run(app, {**FILL, "value": "first"}, NOTHING, timeout=3)
    assert not evs[-1]["ok"] and "nothing changed within 3 s" in evs[-1]["found"]


def test_after_a_name_that_was_read_back_a_click_before_a_check_reads_nothing(monkeypatch):
    """Save, then wait until the dialog is gone: the window list tells that it was there before."""
    app = held_app(monkeypatch)
    app.open("Open")
    app.windows[-1].root.add(Node(role="edit", name="Name", value="", patterns=("value",)))
    app.rules[("Open", "OK")] = lambda a, win, *_: a.close(win)
    passed(run(app, {"do": "set_value", "target": 'window "Open" >> edit', "value": "x"},
               {"do": "click", "target": 'window "Open" >> button "OK"'}, {"do": "wait", "target": 'window "Open"', "state": "gone"}))
    assert app.reads == 2 and app.t <= 2 * READ + 2 * ACT + TICK


def test_one_check_that_could_not_hold_before_does_not_speak_for_the_others():
    """The State still says "ok" from before; the window's closing says nothing about it."""
    app = make_app()
    app.open("Open")
    app.main.root.add(Node(role="edit", name="State", value="ok"))

    def save(a, *_):
        def late(a):
            a.windows = a.windows[:1]
            next(n for n in a.main.root.walk() if n.name == "State").value = "error"
        a.later(0.15, late)
    app.rules[("Main", "Nothing")] = save
    checks = [{"target": 'edit "State"', "value": "ok", "timeout": 1}, {"target": 'window "Open"', "state": "gone"}]
    evs = run(app, {**NOTHING, "expect": checks})
    assert not evs[0]["ok"] and "error" in evs[0]["found"]


def late_dialog(after):
    app = make_app()
    app.later(after, lambda a: a.open("Open"))
    app.rules[("Open", "OK")] = lambda a, *_: a.later(1.5, lambda a: a.main.root.add(Node(role="text", name="done")))
    return app


def test_an_optional_steps_expect_has_the_whole_timeout():
    step = {"do": "click", "target": 'window "Open" >> button "OK"', "timeout": 5, "optional": True}
    passed(run(late_dialog(4.5), {**step, "expect": [{"target": 'text "done"'}]}))


def test_an_optional_message_click_has_the_whole_timeout_to_react():
    app = late_dialog(4.5)
    act = app.act
    app.click = lambda n, shown=None: act(n, "invoke") or "message:click"
    app.rules[("Open", "OK")] = lambda a, *_: a.later(1.5, lambda a: a.windows[-1].root.add(Node(role="text", name="done")))
    passed(run(app, {"do": "click", "target": 'window "Open" >> button "OK"', "timeout": 5, "optional": True}))
