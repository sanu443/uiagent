# 02: `ui_act` waits for a disabled control or menu item

**What to build:** An agent that acts on a control about to be enabled gets the action done, instead of an immediate "is disabled". The wait stays within the call's timeout.

Shared decisions: [spec](../spec.md), "For every wait" and P1. Same function as ticket 03 and `disguised-controls` 01: don't build them at the same time.

**Blocked by:** 01 (the demo app that reacts late, and the error wording)

**Status:** resolved

- [x] `ui_act` waits within its timeout for a disabled target to become enabled, also with `changes: false`
- [x] It waits the same way for a disabled menu item. A missing menu item still fails at once with the list of items there are
- [x] `focus` and `close` still work on disabled controls
- [x] On timeout the error says the control was found but still disabled, and for how long
- [x] The action is sent once; a hung app is still refused as today
- [x] Tests at the `Session.act` seam that fail on the baseline first, plus the probe's "button enabled late" case on the demo app, on a hidden desktop
- [x] Documentation updated: tool description, README tool table, manual, workflow guide, limitations

## Comments

2026-12-17, implementer (branch `wait-for-the-app-wfa-02`):

- **Built**: `Session._wait_enabled` finds the target again until it is enabled; it looks at `IsWindowEnabled` of the control's own window
  every 20 ms and reads the app at once when that changes, else every 0.25 s as before. `Session._invoke_when_enabled` asks
  only the native menu, every 0.1 s. The tree the change report starts from is read after the wait, so the report tells what
  the action did. The timeout covers finding and waiting together.
- **For ticket 01**: the words are `actions.still_disabled(what, seconds)`; `nativemenu.MenuDisabled` tells a disabled item from a
  missing one (`MenuError`); `snapshot.window_enabled(hwnd)` is the cheap question. The demo app has `-Late N` ("Load" enables
  "Go" and Tools > Run, "Late dialog", "Next" turns a wizard page). Ticket 01 still needs the fake Script app's late
  reactions.
- **Evidence**: `tests/unit/test_act_usable.py` (fake clock; 12 of its 15 failed before the change, the other 3 guard what stays),
  `tests/integration/test_late_app.py` on its own hidden desktop, 5 of 5: enabled 1.5 s after "Load", "Go" pressed once and
  answered in 1.8 s, Tools > Run in 1.9 s.
- **Not covered**: a disabled item of a right-click menu fails at once as before. `check` on a disabled box that already has the
  wanted state is waited for and then refused (a Script passes it, ticket 01).
- **Also fixed here, asked by the coordinator**: the dialog that couldn't be read after a click on the demo's "About...". Cause:
  WinForms' Invoke returns only when the click's handler ended, and until then UI Automation answers nobody about that
  process. WinForms buttons and open `MenuStrip` items are now pressed by message (`clickmsg.press`), for `ui_act` and
  Script steps: 6.5 s without the dialog before, 0.6-0.9 s with it listed after. Evidence, what still uses Invoke, and the
  visible desktop: docs/limitations.md. `test_busy_click.py` still passes (a blocking handler is busy, one press per click).
