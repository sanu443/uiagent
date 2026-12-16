# 04: The suite, with the reading commands

**What to build:** The black-box suite with its first group: looking at an app with `windows`, `snapshot`, `find`, `describe`, `menu` and the tree command.

Shared decisions: [spec](../spec.md).

**Blocked by:** 03 (The whole tree, and watching it)

**Status:** ready-for-agent

- [x] One command runs the suite on the built exe, and one option picks a group
- [x] No test file imports uiagent, and a test fails if one does
- [x] Each test has its own folder, data, port and hidden desktop, with no Python or repo reachable for the exe
- [x] A missing exe, or one not built from the current commit, fails the run and says what to do
- [x] The reading commands are checked on the demo app and Notepad++, including no matching window and a wrong selector, with their exit codes
- [x] Afterwards no app, engine or session that the suite started is left, also after a failed or stopped run, and nothing else was closed
- [x] On a failure the run log and the trees are kept and their folder is printed
- [x] The test guide says how to run it and how to add a test

## Comments

**2026-12-16, built (branch `exe-blackbox-tests-04`).** Guide: `docs/blackbox-tests.md`; code: `tests/blackbox/`.

- One command: `py -3 -m pytest tests/blackbox [--group reading] [--exe PATH] [--keep]`. A group is a file `test_<group>.py`;
  an unknown group is a usage error naming the groups. `testpaths` in `pyproject.toml` is now `tests/unit` + `tests/integration`,
  so a bare `pytest` doesn't pick up the suite (it needs a built exe).
- Decision: the exe must name HEAD's commit in `--version`; "(+ local changes)" is accepted when the commit matches (during
  development the tests themselves are usually uncommitted). Ticket 11 may want it stricter for a release.
- Decision: each test gets its own `LOCALAPPDATA` too (sessions and background records have no variable of their own), and
  PATH = System32 + Windows PowerShell only: the Windows folder is left out because it holds `py.exe`. `test_a_box_reaches_no_python_and_no_repo`
  checks with `where` in that environment.
- Decision: the Box's folder is under `%TEMP%\uiagent-bb\<run>\<test>` (outside the repo), not pytest's tmp_path, so a
  failed one survives and is printed under the failure and at the end.
- Cleaning up is by pid + creation time (`procs.py`), never by name. A killed run is cleaned by the next run's `sweep`, which skips
  runs whose pytest still runs (other agents run the suite at the same time). Proven by `test_a_killed_runs_apps_are_closed_by_the_next_run`
  (a child pytest killed while its demo app runs; the app outlives it; the sweep ends it) and `test_closing_ends_what_the_box_started_and_nothing_else`
  (a foreign powershell.exe survives). Ctrl+C: pytest runs fixture teardown; not tested separately.
- Seen while testing (documented in AGENT_MANUAL.md, reading commands): `find` with no match prints nothing and exits 0;
  a selector that can't be parsed exits 1, not 2; `describe` with no match exits 1 with "Did you mean". The WinForms combobox
  reports no ExpandCollapse state (`expand: null`).
- Eclipse starter (`box.eclipse()`, new workspace in the Box) was tried once by hand: window `eclipse-ws - Eclipse IDE` after
  ~30 s, 141 elements, closed cleanly. No test of this group uses it.
- Speed: every exe start costs 2-5 s (one-file unpack); a test with an app takes 20-40 s. The reading group runs in ~8 min.
