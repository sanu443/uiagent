"""A Script step waits until its control or menu item can be used (wait-for-the-app ticket 01), on an app that reacts
late on a fake clock (`fakeapp.LateApp`). A read takes 0.05 fake seconds, the poll is 0.25 s, the default timeout 10 s."""
import pytest

from uiagent import script
from uiagent.model import Node

from .fakeapp import LateApp, btn, edit, main_window
from .test_script_wakes import READ, TICK, ok, run

ACT = 0.1                   # what an action takes on the fake app


def make_app(**main):
    app = LateApp(main=main_window(btn("Go", enabled=False, **main), btn("Load"), *edit("Name"),
                                   ("checkbox", "On", {"patterns": ("toggle",), "toggle": "on", "enabled": False})),
                  menus={"Tools > Run": None})
    app.rules[("Main", "Go")] = app.rules[("Main", "Load")] = lambda *_: None
    return app


def control(app, name) -> Node:
    return next(n for n in app.main.root.walk() if n.name == name)


def enable(name):
    return lambda app: setattr(control(app, name), "enabled", True)


# ------------------------------------------------------------------ controls
@pytest.mark.parametrize("step", [{"do": "click"}, {"do": "select"}, {"do": "set_value", "value": ""},
                                  {"do": "type", "value": "x"}, {"do": "expand"}, {"do": "context_menu", "value": "Run"}],
                         ids=lambda s: s["do"])
def test_an_action_waits_until_its_control_is_enabled_and_is_sent_once(step):
    app = make_app()
    app.context_menus[("Go", "Run")] = None
    app.later(3.0, enable("Go"))
    ok(run(app, {"target": 'button "Go"', **step}))
    assert len(app.log) == 1 and 3.0 <= app.t <= 3.0 + 0.25 + 2 * READ + ACT + 0.25     # a poll, the action, its pause


def test_a_control_with_a_window_of_its_own_is_used_the_moment_windows_enables_it():
    app = make_app(hwnd=77)
    app.later(3.0, enable("Go"))
    ok(run(app, {"do": "click", "target": 'button "Go"'}))
    assert app.t <= 3.0 + TICK + READ + ACT + 0.25


def test_a_control_that_stays_disabled_fails_with_how_long_it_was_waited_for():
    app = make_app()
    ev = run(app, {"do": "click", "target": 'button "Go"', "timeout": 4})[0]
    assert not ev["ok"] and app.log == [] and 4 <= app.t <= 4.6
    assert 'button "Go"' in ev["found"] and "still disabled after 4." in ev["found"]
    assert "keyboard" not in ev["found"] and "mouse" not in ev["found"]


def test_a_control_that_comes_late_and_disabled_has_one_timeout():
    app = make_app()
    app.later(3.0, lambda a: a.main.root.add(Node(role="button", name="New", enabled=False)))
    ev = run(app, {"do": "click", "target": 'button "New"', "timeout": 4})[0]
    assert "still disabled after 1." in ev["found"] or "still disabled after 0.9" in ev["found"]
    assert app.t <= 4.6


def test_a_missing_control_keeps_its_own_message():
    ev = run(make_app(), {"do": "click", "target": 'button "Nope"', "timeout": 1})[0]
    assert "target not found" in ev["found"] and "disabled" not in ev["found"]


def test_a_checkbox_that_is_already_as_wanted_passes_at_once_also_disabled():
    app = make_app()
    ok(run(app, {"do": "check", "target": 'checkbox "On"'}))
    assert app.log == [] and app.t == pytest.approx(READ)
    ev = run(app, {"do": "uncheck", "target": 'checkbox "On"', "timeout": 1})[0]
    assert "still disabled" in ev["found"] and app.log == []


def test_an_optional_step_waits_for_its_control_in_the_same_timeout():
    app = make_app()
    ev = run(app, {"do": "click", "target": 'button "Go"', "optional": True, "timeout": 2})[0]
    assert "still disabled" in ev["found"] and app.t <= 2.6


def test_a_disabled_window_can_still_be_closed():
    app = make_app()
    app.main.root.enabled = False
    ok(run(app, {"do": "close", "target": 'window "Main"'}))
    assert app.windows == [] and app.t <= READ + ACT + 0.25


def test_a_step_that_only_looks_does_not_wait_for_enabled():
    app = make_app()
    ok(run(app, {"do": "wait", "target": 'button "Go"'}, {"do": "expect", "target": 'button "Go"', "state": "disabled"}))
    assert app.t == pytest.approx(READ)


# ------------------------------------------------------------------ menu items
def menu_step(**kw):
    return {"do": "menu", "value": "Tools > Run", **kw}


def no_menu(app):
    app.has_menu = lambda hwnd: bool(app.menus)


@pytest.mark.parametrize("prepare, later", [
    (lambda a: a.disabled_menus.add("Tools > Run"), lambda a: a.disabled_menus.clear()),
    (lambda a: a.menus.pop("Tools > Run") or a.menus.update({"File > Exit": None}), lambda a: a.menus.update({"Tools > Run": None})),
    (lambda a: a.menus.clear(), lambda a: a.menus.update({"Tools > Run": None}))],
    ids=["disabled", "missing", "no menu yet"])
def test_a_menu_step_waits_until_its_item_can_be_chosen(prepare, later):
    app = make_app()
    prepare(app)
    app.later(3.0, later)
    ok(run(app, menu_step()))
    assert app.fired() == ["Tools > Run"] and 3.0 <= app.t <= 3.0 + 0.25 + 2 * READ + ACT + 0.25


def test_a_menu_item_that_stays_disabled_says_so_and_a_missing_one_names_what_there_is():
    app = make_app()
    app.disabled_menus.add("Tools > Run")
    ev = run(app, menu_step(timeout=2))[0]
    assert "'Tools > Run'" in ev["found"] and "still disabled after 2." in ev["found"] and app.fired() == []
    ev = run(app, menu_step(value="Tools > Walk", timeout=1))[0]
    assert "no menu item 'Tools > Walk'; available: ['Tools > Run']" in ev["found"] and "disabled" not in ev["found"]


def test_the_menu_is_found_in_a_window_that_comes_after_a_splash_screen():
    app = make_app()
    main = app.main
    splash = LateApp(main=("window", "Loading", {}, [("text", "Please wait")])).main
    splash.hwnd = splash.root.hwnd = 50
    app.windows = [splash]
    app.later(2.0, lambda a: setattr(a, "windows", [main]))
    asked = []
    real = app.invoke_menu
    app.has_menu = lambda hwnd: hwnd == main.hwnd
    app.invoke_menu = lambda w, path: asked.append(w.hwnd) or (real(w, path) if w.hwnd == main.hwnd else refuse())
    ok(run(app, menu_step()))
    assert asked[-1] == main.hwnd and app.fired() == ["Tools > Run"] and app.t <= 3.0


def refuse():
    from uiagent.nativemenu import MenuError
    raise MenuError("window has no native menu bar")


@pytest.mark.parametrize("step", [{"do": "click", "target": 'button "Go"'}, menu_step()], ids=["control", "menu"])
def test_a_cancel_ends_the_wait_and_nothing_is_sent(step):
    app = make_app()
    app.disabled_menus.add("Tools > Run")
    ev = run(app, step, stop=lambda: app.t > 1.1)[0]
    assert ev["found"] == "cancelled" and app.t <= 1.1 + READ + 0.1 + TICK and app.log == []


def test_an_app_that_is_ready_is_not_slowed_down():
    app = make_app()
    ok(run(app, {"do": "click", "target": 'button "Load"', "expect": [{"target": 'button "Load"'}]}, menu_step()))
    assert app.snapshots == 2 and app.t == pytest.approx(2 * READ + 2 * (ACT + 0.25))


# ------------------------------------------------------------------ an app whose title never stands still
def test_an_app_that_keeps_renaming_its_window_is_not_read_without_pauses():
    """A flashing tool with a percentage in its title."""
    app = make_app()

    def tick(a):
        a.main.root.name = f"Main {a.t:.2f}"
        a.later(0.04, tick)
    app.later(0.04, tick)
    assert not run(app, {"do": "wait", "target": 'button "Nope"', "timeout": 10})[0]["ok"]
    assert app.snapshots <= 10 / (0.25 + READ) + 6               # an app at rest is read 34 times


def test_the_first_change_still_wakes_a_wait_at_once():
    app = make_app()
    app.later(5.0, lambda a: (setattr(a.main.root, "name", "Main *"), a.main.root.add(Node(role="text", name="Done"))))
    ok(run(app, {"do": "wait", "target": 'text "Done"'}))
    assert app.t <= 5.0 + READ + TICK + READ
