# 01: An agent can click a disguised control

**What to build:** `ui_act` clicks a control that the app describes as plain text, such as a WinForms Label with a click handler. The mouse, the keyboard focus and the foreground window stay as they are. The result names the method `message:click`.

Shared decisions: [spec](../spec.md), "The message click", "Before sending" and "Words the model reads". Same function as `wait-for-the-app` 02 and 03: don't build them at the same time.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

- [x] `click` tries the message click after every accessibility action failed or none exists, and before the physical mouse, under every policy. An action that reported busy is not followed by one
- [x] It is sent only to an element with its own window whose rectangle matches, at the centre of the client area, in that window's DPI context. Never to an ancestor
- [ ] A minimized window is shown, and a covered one is brought to the front, both without activation
- [x] Refused with a clear reason, with nothing sent: no window of its own, still covered, or a dialog blocking the window (named)
- [x] It counts as `no-input`, also on a PC limited to it, and passes the same safety gate as any click: "Flash" or "Erase" on a text still asks
- [x] Only `ui_act` uses it for now. Script steps (ticket 03) and Surveys behave as before
- [x] The demo fixture gains a Label with a click handler, a plain caption and an app-drawn menu bar, and keeps its native menu for the tests that use it
- [ ] Desktop tests: visible, covered, minimized, parked, behind a modal dialog, and on a hidden desktop (unproven so far). They check that the app reacted and that mouse and foreground didn't change
- [x] A desktop test opens an item of the app-drawn menu bar, the way into vFlash until this ships
- [x] Unit tests on the fake Windows layer: order of attempts, every refusal, policy and cap
- [x] The instructions, the click tool's description and the manual say that a text reading like a command may be clickable
- [ ] Glossary entry "Disguised control", assumption A18, limitations, file map and test map, as the spec words them

## Comments

2026-12-17, after the code review: the test file was run on the visible desktop by accident, several times, while the user was
working. One test failed each time. Three times it was the Script test, which noted the foreground window before it minimized its own
window; that order is corrected, but not run on a visible desktop since. Once it was `test_minimized_and_covered`, cause not found.
So the two desktop boxes stay open.

2026-12-17, implementer (branch `wait-for-the-app-dc-01`):

- **Built**: `uiagent/clickmsg.py` (checks, then the click; `Win32` is the fake's place), tried by `actions.click(message=True)`,
  which only `Session.act`'s `click` passes. Script steps, Surveys and the other actions that fall back to a click
  (`toggle`, `select`, context menu items) don't send it.
- **Evidence**: `tests/unit/test_clickmsg.py`, and `tests/integration/test_disguised_click.py` run as a program, which
  puts itself on its own hidden desktop: 11 of 11, on the demo app with `-StartPage`, at 125 % display scaling. Covered,
  minimized, minimized while maximized (comes back maximized), parked, behind a dialog, under an always-on-top window
  (refused), a caption, and File > Open project in the app-drawn menu bar.
- **Open, needs the user's desktop** (the user was working on it): that mouse and foreground window stay. On a hidden
  desktop Windows reports no foreground window and no cursor, so the checks there pass without proving it. This also
  holds for "without activation", and for raising a window over the active one of another program. To close both boxes:
  `py -3 -m pytest tests/integration/test_disguised_click.py` on the visible desktop, about 25 s, hands off the mouse.
- **Open, documentation**: everything is written except the spec's "the other problems listed in the handoff of
  2026-12-16". That handoff isn't in the repository, so they couldn't be listed.
- **Decisions**: a dialog over the window refuses the click under the `mouse` policy too (a real click would not get through);
  the other refusals let `mouse` go on to the physical click. A button down whose button up fails is an error and is never
  followed by the mouse. A control covered by another control of the same window is refused without raising the window.
- **Found, not part of this ticket**: on the hidden desktop, also with the code before this change, clicking the demo's "About..."
  *button* (Invoke) opens its modal dialog, and then every read of the app fails after 2 s with the COMError -2146233083, so
  `ui_act` takes 6.6 s and can't list the dialog. The same dialog opened by a message click or a menu reads normally.
  `test_demo_app.py`'s screenshot and park tests fail there too, with and without this change: they take the app's first
  window, which on a hidden desktop is an input indicator.
