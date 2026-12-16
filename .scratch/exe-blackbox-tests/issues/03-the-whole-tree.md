# 03: The whole tree, and watching it

**What to build:** A read-only command that prints an app's complete accessibility tree as JSON, and with `--watch` a timed line for each change.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01 (One baseline)

**Status:** ready-for-agent

- [x] Every captured element appears once, in order, with the fields the spec names; nothing is shortened, merged, guessed or limited
- [x] A minimized window's elements keep the off-screen state UIA reports
- [x] The value of a password field never appears, and the element says it was left out
- [x] `--watch` prints the first tree and then one line per change, survives a moment in which the tree can't be read, and ends when the app closes, after a given time, or when it is stopped
- [x] It works with `--background` while another uiagent process runs a Script on the same app
- [x] The time of one read on Notepad++ and Eclipse is measured and written in the limitations guide
- [x] Works from the built exe; the manual has the command, its fields and an example

## Comments

**Built** (commit 00d4ca0, finished after the merge of tickets 02 and 13-17): `uiagent tree` in `uiagent/tree.py`, captured by
`snapshot.windows_as_reported`; guide [docs/tree.md](../../../docs/tree.md); contract in `AGENT_MANUAL.md`, section `tree`.

**Decisions** (orchestrator's, applied): a password value is printed by no command: `tree` (`left_out`), and also `find`,
`describe`, `ui_read` / `call ui_read` and a failed check (`Node.shown_value`, `Session.read`, `Session.verify`,
`script._state_of`); `snapshot` output is unchanged. `states.offscreen` is UIA's own, also in a minimized window. An element
whose children can't be read has `children_error`, not an empty leaf. `patterns` lists every pattern UIA says it supports
(`_uia.ALL_PATTERNS`, by UIA's names). Own decisions: control view, not raw view (documented); a dialog UIA lists twice is
kept once, at its deepest listing (same hwnd + runtime id + control type); output is ASCII JSON (valid UTF-8, safe in any
code page); `--watch` prints only when `windows` differs (focus and rectangles count); "closed" is decided from the pid's
start time, never from one empty read; `--pid` added for two copies of one program; `--background` runs the copy on the
hidden desktop in a kill-on-close job, and the exe's process ends with its unpacker, so ending the process you started
ends the witness.

**Evidence** (2026-12-16, built exe `dist\uiagent.exe`, `UIAGENT_EXE` set):
- `py -3 -m pytest tests/unit -q`: 871 passed.
- `tests/integration/test_tree.py` with `UIAGENT_BACKGROUND=1`: 7 passed (Notepad++ ran alone once another agent's copy had
  closed). Covers: same elements, order and off-screen state as pywinauto on a minimized window; the 130-character name whole;
  the password never printed by tree/find/describe/snapshot; both PowerShells, pipe and `>` file; a witness that sees each
  step of another process's Script and ends `closed`; ended by killing it, by closing its output, by `--seconds`, by Ctrl+C.
- By hand with the exe on its own hidden desktop: `tree --watch` beside `uiagent test` run twice by another process, on
  Notepad++ (new-tab Script) and Eclipse (a fresh workspace, File > New > Project... and Cancel): both Scripts passed, the
  witness printed each change and ended `closed` after `background close`, with one unreadable read waited out. Read times
  are in docs/limitations.md. Eclipse's wizard appeared sometimes under its owner, sometimes at the top level, once each read:
  the manual tells readers to search the whole tree.

