# 01: A Script step waits until its control or menu item can be used

**What to build:** A Script that clicks a button which is still disabled waits for it, instead of failing in under 0.1 s. A `menu` step waits the same way while its item is disabled or missing, or while the window has no menu yet. If time runs out, the step says the control was found but still disabled, and for how long.

Shared decisions: [spec](../spec.md), "For every wait" and P1.

**Blocked by:** 07 (it changes the same waits)

**Status:** resolved

- [x] The fake Script app can react late on its fake clock: a dialog, a page or an enabled flag that changes some fake seconds after a press. The WinForms demo app gets an option that does the same (used by tickets 02, 03 and 05)
- [x] Action steps wait until the target exists and is enabled, within the step's timeout. `wait`, `expect` and `read` are unchanged
- [x] A `check` or `uncheck` whose box already has the wanted state still passes at once, also when the box is disabled
- [x] `menu` steps wait while the item is disabled or missing, or the window has no menu
- [x] On timeout the error says "still disabled" with the time waited, and doesn't suggest the keyboard or the mouse. A missing target or item keeps its own message
- [x] The action is sent once; a busy app is still never pressed again; a cancel ends the wait
- [x] An app that is ready at once is not slowed down
- [x] Tests at the Script-run seam that fail on the baseline first, plus the probe's two Script cases for P1 on the demo app, on a hidden desktop
- [x] Documentation updated: workflow and Practice guides, limitations, manual, file and test maps

## Comments

2026-12-17, implementer (branch `wait-for-the-app-wfa-01`):

- **Built**: `Runner.usable` (an action's control: there and enabled, one timeout for both, also for an `optional` step) and
  `Runner._choose_menu` (item disabled or missing, no menu yet, also a menu that comes with another window after a splash screen).
  A control with a window of its own is seen the moment Windows enables it (`window_enabled`, every 20 ms), others at the next
  read. The words are ticket 02's `actions.still_disabled`. `fakeapp.LateApp` is the fake app that reacts late, the demo's `-Late N`
  the real one.
- **Not waited for**: `close`; a checkbox already as wanted; a control on Practice's deny list; a menu path that ends at a submenu
  (`MenuPathError`, new: no waiting makes it right); a disabled item of a right-click menu, as in ticket 02.
- **Accepted cost** (in the limitations): a misspelled menu path now fails after the step's timeout, not at once. `type` and `keys`
  on a disabled control wait too; before, they were posted. So the last case of `test_hello_draft.py` (typing into the window behind
  the Save As dialog) now fails with "still disabled" instead of "name the control", which the unit tests still cover.
- **Asked for by the coordinator**: an app that keeps renaming its window is no longer read without pauses. The first change wakes a
  wait at once; each further one in a row at most after 0.04, 0.08, 0.16, then 0.25 s. On a title changing every 0.04 s for 10 s: 202
  reads before, at most 39 now (34 for an app at rest).
- **Evidence**: `tests/unit/test_script_usable.py` (24 tests, 18 failed before the change, 6 guard what stays);
  `tests/integration/test_late_app.py` on its own hidden desktop, 9 of 9: enabled 1.5 s after "Load", "Go" and Tools > Run used once by a
  Script 1.7 and 1.5 s later. Unit tests: 1368 passed.
