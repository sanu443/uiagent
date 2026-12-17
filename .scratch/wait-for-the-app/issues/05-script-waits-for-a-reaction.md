# 05: A Script doesn't act on a screen that hasn't reacted

**What to build:** Between two actions, a Script waits until the app visibly reacted to the first one, instead of a fixed 0.25 s. If there is no reaction within 2 s it goes on, and the run marks that step. The probe's wizard case no longer writes page 2's value into page 1.

Shared decisions: [spec](../spec.md), P3, including its speed condition and fallback.

**Blocked by:** 01 (the fake app that reacts late), 03 (watching for a visible change)

**Status:** ready-for-human

- [ ] Speed measured before the change: the Eclipse, Excel and Notepad workspace Scripts (median of 3 runs) and the existing measuring harness
- [x] When the next step is another action, the runner goes on at the first visible change, or after the 2 s limit
- [x] It doesn't wait when the step has its own `expect`, or when the next step is a `wait` or `expect`
- [x] A step that saw no change passes, and its step event, the run record and the run log carry a mark saying so
- [x] The steps inside a `ui_batch` follow the same rule
- [x] Every action is sent once; a cancel ends the wait; saved Scripts run unchanged
- [ ] Speed measured after: no workspace Script takes more than 10 % longer. If that can't be met, keep today's pause, ship the authoring rule, write the measurement in the limitations, and say here which boxes were dropped
- [x] The authoring rule is in the agent's prompt, the `add-script` skill and the manual: after an action that changes the screen, `wait` for something only the new screen has
- [x] Tests at the Script-run seam that fail on the baseline first, plus the probe's wizard case on the demo app, on a hidden desktop. Tests that zeroed the old pause still test what they did
- [x] Documentation updated: workflow, Practice and Studio guides, limitations with the rejected ideas from the spec, test map
- [x] From the [speed addendum](../speed.md): a changed window list counts as a reaction without reading; the read made to see a reaction is the next step's read; the working hello Script takes at most 2.0 s (median of 5), measured with `measure_script.py`. Also blocked by 07

## Comments

2026-12-17, after the code review (branch `wait-for-the-app-review`), each with a test in `test_script_reaction.py` or `test_act_watch.py`
that failed first:

- After a file dialog's name was read back, the next action was compared with the tree from before the name: the name counted as its
  reaction. That tree now serves only the search (`Runner._stale`). A click before a check still reads nothing.
- One check that could not hold before dropped the pause for all. Now one that may have held before brings it back. `ui_act` with
  `expect` follows the same rule (`Session._old_pause`).
- An `optional` step's `expect`, and the wait for a message click's effect, have the step's whole timeout, not what finding left.
- `ui_batch` watches its last action against the tree just before it, and still reports the whole batch.
- `measure_script.py`: medians 1.56, 1.68, 1.59 and 1.60 s of 5 runs each, the right file every time.

2026-12-17, after the merge: the cause of the failing `measure_script.py` was found and fixed. The dialog fills in its suggested
name and selects it a moment later; text typed in between lands in front of it, while every step says ok. `type` in a file
dialog's name box now replaces the name and reads it back (`filedialog.type_name`). After such a read-back the next action uses the
tree it already has. Result: `measure_script.py` 1.59 s (median of 5); 24 more runs, half with `set_value`, medians 1.64 and 1.73 s,
each with the right file. The two speed boxes stay open only for the Windows 11 Notepad Script.

2026-12-17, implementer (branch `wait-for-the-app-wfa-01`): built; two boxes open, for one missing measurement.

- **Built**: `Runner._after` and `_reacted`; `script.checks_after` says which check decides instead. In a `ui_batch` and a recipe:
  `Session.act(watch="between")`, chosen by `recipe._acts_next`. The mark is `no_reaction: true` with a `note`.
- **Decisions**: the end of a Script is no "next action": it keeps the old pause. A `read` counts as an action, it would read the old
  screen. A check that already held before the action can't tell, so it gets the old pause too. A moved focus is no reaction, as in
  `ui_act`. An action that can't change anything (`model.changes_nothing`), a password field and a busy app aren't waited for.
  Typed text must have arrived in full, not only its first letter.
- **Open, both speed boxes**: the Windows 11 Notepad Script (`save-a-note`) was not measured, before or after: Notepad is one app
  for the whole user and would reopen their tabs. Measured: Notepad++, Eclipse and Excel, none slower (numbers in
  docs/limitations.md). The Eclipse and new-tab numbers are from just before a last change (the first read waits up to 0.25 s, not
  0.1 s, where reading is slow); hello and Excel are from after it.
- **hello Script**: series medians 1.88, 1.92, 1.84, 1.94 s (old code in turn: 2.61, 2.59, 2.57, 2.53).
- **`measure_script.py` fails on this PC since about 19:25, on the old code too**: its `type` into "File name:" lands before the suggested name
  ("hello0.txtnew 2") instead of replacing it. Cause not found. It passed before that, with medians of 1.84 to 2.06 s. The series
  above ran its same steps in a temporary copy without the check of the file's content. Scripts that use `set_value` there, as the manual says,
  are not affected (`test_hello_draft.py` passes).
- **Evidence**: `tests/unit/test_script_reaction.py` (10 of its first 19 tests failed before the change), `test_act_watch.py` (batch),
  `test_runlog.py` (mark in log and record); `tests/integration/test_late_app.py` on a hidden desktop, 14 of 14, whose wizard and mark
  cases fail on the old code. Unit tests: 1427 passed. One earlier run had a single aborted local connection in
  `test_studio_reads.py`, which then passed 5 of 5 times.
- **Fakes that never reacted** were given the reaction of the real app (`test_script_misses.py`, `test_script_wakes.py`), or an `expect`
  (`test_script_usable.py`); their assertions stay, but for one more read in the last.
