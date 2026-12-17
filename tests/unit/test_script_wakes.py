"""A Script step reads only what it needs and wakes when the app changes (wait-for-the-app ticket 07, ADR 0006): run
through `script.run` on an app that reacts late on a fake clock and can list its windows (`fakeapp.LateApp`). A read
takes 0.05 fake seconds, the poll is 0.25 s."""
import pytest

from uiagent import script
from uiagent.model import Node

from .fakeapp import LateApp, btn, dialog, edit, main_window

READ, TICK = 0.05, 0.02


def make_app(**kw):
    app = LateApp(main=main_window(btn("Go"), *edit("Name"), ("text", "Ready")),
                  menus={"File > New...": "New"}, dialogs={"New": dialog("New", *edit("Title"), btn("OK"))}, **kw)
    app.rules[("Main", "Go")] = lambda *_: None
    return app


def run(app, *steps, **kw):
    return [e for e in script.run({"title": "t", "steps": list(steps)}, {}, app, **kw) if e["type"] == "step"]


def ok(evs):
    assert all(e["ok"] for e in evs), evs
    return evs


# ------------------------------------------------------------------ the main window
def test_a_menu_step_does_not_list_the_menu_to_find_the_main_window():
    app = make_app()
    ok(run(app, {"do": "menu", "value": "File > New..."}))
    assert app.fired() == ["File > New..."] and app.menu_walks == 0


def test_a_backend_that_cannot_tell_lists_the_menu_as_before():
    app = make_app()
    app.window_list = app.has_menu = None
    ok(run(app, {"do": "menu", "value": "File > New..."}))
    assert app.menu_walks == 1


def test_the_menu_is_chosen_in_the_window_that_had_one_at_the_start():
    """A second window with a menu opens later, above the first: the menu steps stay in the first one."""
    app, asked = make_app(), []
    app.rules[("Main", "Go")] = lambda a, *_: a.windows.insert(0, a.windows.pop()) if a.open("New") else None
    app.has_menu = lambda hwnd: True
    app.invoke_menu = lambda w, path: asked.append(w.hwnd)
    ok(run(app, {"do": "click", "target": 'button "Go"'}, {"do": "menu", "value": "File > New..."}))
    assert asked == [app.main.hwnd]


# ------------------------------------------------------------------ waits wake on a changed window list
@pytest.mark.parametrize("late", [0.31, 0.42, 0.53, 0.64, 1.07, 3.33])
@pytest.mark.parametrize("do", ["wait", "expect", "click", "read"])
def test_a_wait_ends_as_soon_as_the_window_is_there(late, do):
    app = make_app()
    app.later(late, lambda a: a.open("New"))
    ok(run(app, {"do": do, "target": 'window "New" >> button "OK"', **({"as": "x"} if do == "read" else {})}))
    paused = 0.25 if do == "click" else 0           # the pause after an action
    assert app.t - paused <= late + 2 * READ + TICK + 0.11 * (do == "click")


def test_a_change_during_a_read_is_seen_at_once():
    app = make_app()
    app.later(0.03, lambda a: a.open("New"))        # the first read has begun, without the dialog
    ok(run(app, {"do": "wait", "target": 'button "OK"'}))
    assert app.t == pytest.approx(2 * READ) and app.snapshots == 2


def test_a_window_the_app_is_still_opening_is_not_read_around():
    """The first read waits a moment for the window the step names (a read begun now would block until it is there)."""
    app = make_app()
    app.later(0.1, lambda a: a.open("New"))
    ok(run(app, {"do": "wait", "target": 'window "New"'}))
    assert app.snapshots == 1 and app.t <= 0.1 + TICK + READ


def test_a_window_windows_does_not_list_is_still_found_in_the_tree():
    """A window drawn inside another one: only UIA knows it."""
    app = make_app()
    inner = Node(role="window", name="Inner")
    app.main.root.add(inner)
    ok(run(app, {"do": "wait", "target": 'window "Inner"'}))
    assert app.snapshots == 1 and app.t <= 0.25 + READ + 1e-6


def test_waiting_for_a_window_to_be_gone_does_not_wait_for_it_to_come():
    app = make_app()
    ok(run(app, {"do": "wait", "target": 'window "New"', "state": "gone"},
           {"do": "click", "target": 'button "Go"', "expect": [{"target": 'window "New"', "state": "gone"}]}))
    assert app.t == pytest.approx(2 * READ + 0.1 + 0.25)            # two reads, the click, the pause after it


def test_a_wait_for_the_app_to_show_a_window_wakes_too():
    app = make_app()
    app.windows = []
    app.later(0.5, lambda a: a.windows.append(a.main))
    ok(run(app, {"do": "wait", "target": 'window "Main"'}))
    assert app.t <= 0.5 + 2 * READ + TICK


def test_the_tree_decides_not_the_window_list():
    """A renamed window wakes the wait; the step goes on only when its target is there."""
    app = make_app()
    app.later(0.4, lambda a: setattr(a.main.root, "name", "Main *"))
    app.later(2.0, lambda a: setattr(next(n for n in a.main.root.walk() if n.name == "Ready"), "name", "Done"))
    ok(run(app, {"do": "wait", "target": 'text "Done"'}))
    assert 2.0 <= app.t <= 2.0 + 0.25 + 2 * READ


def test_an_unchanged_app_is_read_as_often_as_before():
    app = make_app()
    assert not run(app, {"do": "wait", "target": 'button "Nope"', "timeout": 3})[0]["ok"]
    assert 9 <= app.snapshots <= 12                 # 3 s of a read (0.05 s) and a pause (0.25 s), then the report


def test_a_cancel_ends_a_wait_within_a_moment():
    app = make_app()
    ev = run(app, {"do": "wait", "target": 'button "Nope"'}, stop=lambda: app.t > 1.1)[0]
    assert ev["found"] == "cancelled" and app.t <= 1.1 + READ + 2 * TICK


# ------------------------------------------------------------------ a tree is used again when nothing was done since
def test_steps_that_only_look_share_one_read_with_the_next_action():
    app = make_app()
    app.open("New")
    ok(run(app, {"do": "wait", "target": 'window "New"'},
           {"do": "expect", "target": 'window "New" >> button "OK"', "state": "enabled"},
           {"do": "read", "target": 'window "New" >> edit[label="Title"]', "as": "x"},
           {"do": "click", "target": 'window "New" >> button "OK"'}))
    assert app.snapshots == 1 and app.fired() == ["OK"]


def test_a_window_that_opened_during_the_read_that_shows_it_is_no_reason_to_read_again():
    """A slow app: the read begins before the dialog is there and ends with it."""
    app = make_app()
    app.open("New")
    listed = [app.window_list()[:1]]                                # the list before the read, then the real one
    real = app.window_list
    app.window_list = lambda: listed.pop() if listed and app.snapshots == 0 else real()
    ok(run(app, {"do": "wait", "target": 'window "New"'}, {"do": "click", "target": 'window "New" >> button "OK"'}))
    assert app.snapshots == 1


def test_after_an_action_the_app_is_read_again():
    """And only once: the read that shows the first click's reaction is the second one's (ticket 05)."""
    app = make_app()
    app.rules[("Main", "Go")] = lambda a, *_: a.main.root.add(Node(role="text", name="Done"))
    ok(run(app, {"do": "click", "target": 'button "Go"'}, {"do": "click", "target": 'button "Go"'},
           {"do": "wait", "target": 'button "Go"'}))
    assert app.snapshots == 3


def test_an_actions_own_expect_gives_the_next_step_its_tree():
    app = make_app()
    ok(run(app, {"do": "click", "target": 'button "Go"', "expect": [{"target": 'button "Go"'}]},
           {"do": "click", "target": 'button "Go"'}))
    assert app.snapshots == 2


def test_an_optional_step_acts_on_the_tree_that_showed_its_target():
    app = make_app()
    ok(run(app, {"do": "click", "target": 'button "Go"', "optional": True}))
    assert app.snapshots == 1 and app.fired() == ["Go"]


def test_a_step_whose_target_is_not_in_the_earlier_tree_reads_again_at_once():
    app = make_app()
    app.later(READ + 0.001, lambda a: setattr(next(n for n in a.main.root.walk() if n.name == "Ready"), "name", "Done"))
    for ev in script.run({"title": "t", "steps": [{"do": "wait", "target": 'text "Ready"'},
                                                  {"do": "wait", "target": 'text "Done"'}]}, {}, app):
        assert ev.get("ok", True)
        if ev.get("index") == 0:
            app.sleep(0.01)
    assert app.snapshots == 2 and app.t == pytest.approx(2 * READ + 0.01)       # no pause before a read that is due


def test_an_earlier_tree_never_fails_a_check():
    """The tree of the step before still shows the control the app has just removed."""
    app = make_app()
    for ev in script.run({"title": "t", "steps": [{"do": "wait", "target": 'button "Go"'},
                                                  {"do": "wait", "target": 'button "Go"', "state": "gone", "timeout": 0}]},
                         {}, app):
        assert ev.get("ok", True), ev
        if ev.get("index") == 0:
            go = next(n for n in app.main.root.walk() if n.name == "Go")
            go.parent.children.remove(go)


@pytest.mark.parametrize("since, reads", [(lambda a: a.sleep(0.4), 1), (lambda a: a.sleep(0.6), 2),
                                          (lambda a: a.open("New"), 2), (lambda a: setattr(a, "answers", False), 2)],
                         ids=["fresh", "too old", "another window", "not answering"])
def test_an_earlier_tree_is_trusted_only_while_it_is_fresh(since, reads):
    app = make_app()
    for ev in script.run({"title": "t", "steps": [{"do": "wait", "target": 'button "Go"'},
                                                  {"do": "click", "target": 'button "Go"'}]}, {}, app):
        if ev.get("index") == 0:
            since(app)
    assert app.snapshots == reads and app.fired() == ["Go"]
