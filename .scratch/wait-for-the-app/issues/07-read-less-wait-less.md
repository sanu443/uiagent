# 07: A Script step reads only what it needs and wakes when the app changes

**What to build:** The overhead that isn't the app's goes: the menu walk, whole reads where one window is named, reads repeated with nothing done in between, and sleeping on after the window is already there.

Shared decisions: [speed addendum](../speed.md), decisions 1 to 5.

**Blocked by:** None (can start immediately). Ticket 06 works on selectors and typing at the same time.

**Status:** resolved

- [x] `tests/integration/measure_script.py`: the working hello Script on its own Notepad++ on a hidden desktop, per step the time spent in reads, menu, actions and sleeps. Baseline written below first
- [x] The main window is found without listing its menu (Backends that can't tell keep today's way)
- [x] Decision 3: one window read by its handle; the 1000-element limit no longer keeps small apps on whole reads
- [x] Decision 2: every wait of the runner and of Script checks wakes on a changed window list; cancel still ends it
- [x] Decision 4: a tree is used again only when no action was sent since
- [x] Answers stay the ones of a whole read: the tests of scoped reads and the runner keep passing, or a changed one says why
- [x] The working Script takes at most 2.9 s (the pause after an action still there), Eclipse and Excel are not slower
- [x] ADR 0006 in `docs/adr/`: ask the cheapest source that can tell, with the measurements and the rejected ideas
- [x] Documentation updated: "Speed and turns" in the limitations, workflow guide, Practice guide, file and test maps

## Comments

**2026-12-17, built.** Main pieces: `uiagent/windowlist.py`, `scope.read_listed`, `Runner.until` / `changed` / `keep` / `_listed_main`
(`practice.py`), ADR 0006. All timings on a hidden desktop on this PC while other agents worked on it, seconds.

| | before (1288834) | after |
|---|---|---|
| Working hello Script (`measure_script.py`) | 5.92, 5.43, 4.59, 4.45 (medians of 5) | 2.79 (median of 25, all passed, file right each time); 2.63 and 2.49 (medians of 5) after merging ticket 06. While the PC was busier: 3.01 |
| The user's draft (`test_hello_draft.py`) | 4.5 (ticket 06's number) | 3.07, and 3.60 in a second run under load (medians of 5) |
| Eclipse: New > Project, filter, cancel | 4.38 (median of 5) | 1.66 |
| Excel: table-and-sort | 38.1 (median of 3) | 20.2 |
| `measure_reads.py`, step + expect / wait / close + expect | Notepad++ 1.00 / 0.64 / 0.97, Eclipse 1.89 / 0.91 / 1.79 | 0.50 / 0.18 / 0.60, 0.42 / 0.12 / 0.74 |

The Eclipse and Excel Scripts were played by a throwaway probe, not by a test in the repo. On Eclipse's New Project dialog and
Excel's main window, a window read by its handle gave the same elements, properties and order as the whole read.

Decisions taken here, beyond the five shared ones:

- A window that a step names and Windows doesn't list yet gets up to 0.25 s before the first read. Without it the read started
  while Notepad++ opened the dialog, blocked, and was a whole one (about 0.25 s lost).
- A `menu` step reads no tree at all. Ticket 05 must take what it compares with itself (`Runner.windows()` costs nothing).
- An earlier step's tree also needs the same window list and an app that answers: otherwise an action could go to an app that hung
  after the read, where a new read would have waited. It never fails a step.
- A title that something inside the app's windows also has (by window handle) makes the step read as before.

Tests changed: `test_a_script_step_in_a_dialog_of_a_big_app_reads_only_the_dialog` expects one scoped read instead of two, because
the click uses the tree of the `wait` before it (decision 4). `test_a_small_app_is_always_read_whole` is now about a window that Windows
doesn't list (decision 3).

For tickets 01 and 05: a reaction is `seen = runner.windows()` before the action, `runner.changed(seen, seconds)` after it (cancel
ends it); a wait with another condition is `runner.until(selector, holds, timeout)`. `fakeapp.LateApp.later(seconds, fn)` is the fake app
that reacts late. On the WinForms demo it is ticket 02's `-Late N`.
