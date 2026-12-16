"""Script steps an ECU-flashing app needs (http-api ticket 12, AGENT_MANUAL.md "SCRIPTS"): waiting out a long busy
action (a progress bar, an app that does not answer while it works, a cancel in the middle of the wait), reading a
value into the run's result, and a step for a dialog that appears only sometimes. On a fake flashing app whose
clock is the fake time of the Backend."""
from uiagent import _uia
from uiagent import script as SC

from .fakeapp import FakeApp, btn, dialog, main_window

BAR = 'window "Main" >> progressbar "Progress"'
STATUS = 'window "Main" >> text[aid="status"]'
FLASH = 'window "Main" >> button "Flash"'
UP_TO_DATE = 'window "Up to date" >> button "OK"'


class FlashApp(FakeApp):
    """Flash takes `seconds` of fake time: the bar goes 0..100, the status says "Flashing..." then "Done: 0x2A".
    While it flashes the app does not answer for `busy` (start, end) seconds after the press. `asks`: Flash first
    opens "Up to date" (an OK dialog that appears only sometimes). `blocks`: the press itself blocks the app (a flash run
    on its UI thread): the Backend's `act` then answers "busy", as PywinautoBackend does."""

    def __init__(self, seconds=600.0, busy=None, asks=False, blocks=False):
        super().__init__(main=main_window(btn("Flash"), ("progressbar", "Progress", {"range_value": 0.0}),
                                          ("text", "Idle", {"aid": "status"})),
                         dialogs={"Up to date": dialog("Up to date", btn("OK"), cancel=False)},
                         rules={("Main", "Flash"): self._press})
        self.seconds, self.busy, self.asks, self.pressed, self.blocks = seconds, busy, asks, None, blocks

    def act(self, node, action, value=None):
        before = self.pressed
        out = super().act(node, action, value)
        return "busy" if self.blocks and self.pressed is not before else out

    def _press(self, app, win, node, action, value):
        self.pressed = self.t
        if self.asks:
            self.open("Up to date")

    def snapshot(self):
        if self.pressed is not None:
            gone = self.t - self.pressed
            if self.busy and self.busy[0] <= gone < self.busy[1]:
                self.t += 0.05
                raise _uia.NotAnswering("the app (pid 7) does not answer")
            done = min(100.0, 100.0 * gone / self.seconds)
            for n in self.main.root.walk():
                if n.role == "progressbar":
                    n.range_value = done
                if n.aid == "status":
                    n.name = "Done: 0x2A" if done >= 100 else "Flashing..."
        return super().snapshot()


def run(steps, app=None, stop=None, timeout=1.0):
    app = app or FlashApp()
    evs = list(SC.run({"title": "flash", "steps": steps}, {}, app, timeout=timeout, poll=1.0, stop=stop))
    return app, evs


def failed(evs):
    return next((e for e in evs if e["type"] == "step" and not e["ok"]), None)


def test_a_wait_follows_a_progress_bar_to_its_end():
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 1800},
                    {"do": "expect", "target": STATUS, "name": "Done: 0x2A"}])
    assert evs[-1]["ok"], failed(evs)
    assert 600 <= app.t - app.pressed < 620                     # it waited the flash out, no longer
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 60}])
    assert not evs[-1]["ok"] and "range_value" in failed(evs)["found"]


def test_a_range_check_is_a_number():
    try:
        SC.check_conditions({"steps": [{"do": "wait", "target": BAR, "range_at_least": "full"}]})
    except ValueError as e:
        assert "range_at_least" in str(e)
    else:
        raise AssertionError("a range check that is no number was taken")


def test_a_wait_waits_out_an_app_that_does_not_answer_until_its_timeout():
    busy = FlashApp(busy=(5, 300))                              # busy for almost 5 minutes after the press
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 1800}], busy)
    assert evs[-1]["ok"], failed(evs)
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 120}], FlashApp(busy=(5, 300)))
    assert not evs[-1]["ok"] and "does not answer" in failed(evs)["found"]


def test_a_cancel_ends_a_long_wait_at_once():
    app = FlashApp()
    asked = []

    def stop():
        asked.append(app.t)
        return app.pressed is not None and app.t - app.pressed > 30
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 1800}], app, stop)
    assert not evs[-1]["ok"] and failed(evs)["found"] == "cancelled" and app.t - app.pressed < 40


def test_a_read_step_puts_a_value_into_the_runs_result():
    app, evs = run([{"do": "click", "target": FLASH},
                    {"do": "wait", "target": BAR, "range_at_least": 100, "timeout": 1800},
                    {"do": "read", "target": STATUS, "as": "result"},
                    {"do": "read", "target": BAR, "as": "progress", "what": "range_value"}])
    assert evs[-1]["ok"], failed(evs)
    assert evs[-1]["outputs"] == {"result": "Done: 0x2A", "progress": "100.0"}
    assert [e.get("output") for e in evs if e["type"] == "step"][2] == {"result": "Done: 0x2A"}
    app, evs = run([{"do": "read", "target": 'window "Main" >> text "Nope"', "as": "x"}])
    assert not evs[-1]["ok"] and evs[-1]["outputs"] == {}


def test_a_read_step_needs_a_name_for_its_value():
    for bad in ({"do": "read", "target": STATUS}, {"do": "read", "target": STATUS, "as": "x", "what": "colour"}):
        try:
            SC.normalize({"steps": [bad]})
        except ValueError as e:
            assert "read" in str(e)
        else:
            raise AssertionError(f"taken: {bad}")


def test_an_optional_step_is_skipped_when_its_target_does_not_appear():
    ok_step = {"do": "click", "target": UP_TO_DATE, "optional": True, "timeout": 3}
    app, evs = run([{"do": "click", "target": FLASH}, ok_step], FlashApp(asks=True))
    assert evs[-1]["ok"] and app.fired()[-1] == "OK" and "skipped" not in evs[2]
    app, evs = run([{"do": "click", "target": FLASH}, ok_step], FlashApp(asks=False))
    assert evs[-1]["ok"] and evs[2]["skipped"] is True and app.fired() == ["Flash"]
    assert "if it appears" in SC.say(ok_step)


def test_a_parameter_is_typed_as_it_is_never_as_key_names():
    """`{F12}` in a type step's own text is a key; in a Parameter's value it is text (a free-text value with braces)."""
    script = {"title": "t", "params": [{"name": "t"}],
              "steps": [{"do": "type", "target": "edit", "value": "${t}{Enter}"},
                        {"do": "set_value", "target": "edit", "value": "${t}"}]}
    typed, written = SC.concrete(script, {"t": "if {x} then"})[:2]
    assert typed["value"] == "if {{x}} then{Enter}" and written["value"] == "if {x} then"
