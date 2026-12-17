# 03: `ui_act` reports a change when it comes

**What to build:** After an action, `ui_act` watches the app and answers as soon as something changed. A dialog that opens after 1.5 s is listed and learned. If nothing changes it says so after 2 s, with the time it watched.

Shared decisions: [spec](../spec.md), P2. This ticket owns the "watch for a visible change" that ticket 05 and the [disguised-controls](../../disguised-controls/spec.md) tickets 03 and 04 reuse. Same function as ticket 02 and `disguised-controls` 01: don't build them at the same time.

**Blocked by:** 01 (the demo app that reacts late)

**Status:** resolved

- [x] With a change report, the reply comes at the first visible change, or after the limit (2 s by default) with wording that gives the time watched
- [x] A dialog that opens late is in `opened`, and the GUI map learns it
- [x] With `expect`, the check decides how long to wait and the report describes the app after it. There is no second wait
- [x] `changes: false` and a busy app answer as today; an unreadable tree right after an action is still waited out
- [x] In `ui_batch`, only the combined report at the end waits for a change. The steps in between stay as they are until ticket 05
- [x] The action is sent once, and an app that reacts at once is not slowed down
- [x] The model's instructions and the tool description say: when nothing changed, check or wait before repeating the action
- [x] New assumption A19, "An app's reaction to an action shows in its tree within 2 s", with the status and evidence from the spec (A18 belongs to `disguised-controls`)
- [x] Tests at the `Session.act` seam that fail on the baseline first, plus the probe's "dialog opens late" case on the demo app, on a hidden desktop. Tests that zeroed the old pause still test what they did
- [x] Documentation updated: README tool table, manual, workflow guide, limitations (the first change may not be the last one; give an `expect` for a certain result)

## Comments

2026-12-17, implementer (branch `wait-for-the-app-wfa-03`):

- **Built**: `Session._watch(before, focus, limit)` returns (tree, why unreadable, change report). It reads at once after the action,
  then when `windowlist.windows` changed (looked at every 20 ms), else every 0.25 s, for 2 s (`WATCH_SECONDS`). Woken for
  nothing, it pauses in full before it listens to the list again, so a title that never rests can't cause reads without pauses.
- **With `expect`** the check runs first, and the read it passed on is also the report's (`Session._expect`), so one read less.
  An app that hangs for a moment is now checked when it answers again; still hanging after the check's 5 s, the reply is
  `busy` as before.
- **Decisions**: a moved focus alone doesn't end the watch, because a press moves the focus before the app does anything (only
  `focus` counts it). A menu that is only listed isn't watched. `act(watch=False)` keeps the old 0.3 s pause and single read:
  batch and recipe steps (ticket 05 can drop it there) and `explore`, which waits itself. A batch whose last step is a check
  isn't watched after it.
- **Also**: `check` / `uncheck` on a box that already has the state sends nothing and succeeds at once, disabled or not. A read
  that fails right after an action is tried again after 0.05 s, then slower (was 0.25 s).
- **Evidence**: `tests/unit/test_act_watch.py` (fake clock; 10 of its first 14 failed before the change, the rest guard what
  stays), `tests/integration/test_late_app.py` 8 of 8 on its own hidden desktop: the dialog 1.5 s late is answered in 1.8 to 2.4 s,
  listed and in the map.
- **Speed**, `ui_act` on Notepad++, hidden desktop, median of 5, before and after: open Find 0.69 / 0.44 s, close it 0.65 / 0.37 s,
  new tab 0.58 / 0.32 s, select a tab 0.55 / 0.28 s, with `expect` 0.91 / 0.42 s. Save As (slow to open) 1.5 / 1.4 s and its Cancel
  1.10 / 0.95 s in alternating runs. An action that changes nothing: 0.6 / 2.4 s, which is the price of the honest answer.
- **Not tested**: Eclipse with this code, vFlash, a slow PC (A19).
