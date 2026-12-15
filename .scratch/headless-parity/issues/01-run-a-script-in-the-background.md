# 01: Run a Script in the background

**What to build:** `uiagent test <app>/<script> --start --background` starts the app on a separate hidden desktop, runs the Script there and reports as usual, while the user keeps working. Notepad++ becomes a registered app in the workspace with a first hand-written Script (new tab, type text, check it).

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-15)

- [x] The Notepad++ Script passes in the background twice in a row, and an existing or small new Eclipse Script passes once
- [x] During those runs the foreground window never belongs to the test app and uiagent never moves the cursor (checked by an integration test)
- [x] `windows`, `snapshot`, `find`, `describe` and `menu` can look at apps on the background desktop
- [x] If the app is already open on the user's desktop, the run stops with exit 2 and names the flags that answer; nothing is opened there
- [x] Notepad++ starts with its normal session; Scripts work only in a new tab and leave existing tabs and unsaved notes unchanged
- [x] What the run started can be closed by a command, and only that; a failed run leaves no hidden app without saying so
- [x] Without `--background`, behaviour is unchanged
- [x] Works from source and from the built exe

## Comments

### 2026-12-15, implementation

Everything about the hidden desktop is in `uiagent/background.py`; [docs/background.md](../../../docs/background.md) explains it.
What tickets 03, 04 and 06 reuse:

| Need | Call |
|---|---|
| Run a uiagent command on the hidden desktop | `if B.here() != B.name(): return B.run(args)` (waits, passes stdio through, returns the exit code; `desktop=` picks another one, `B.USER_DESKTOP` is the user's) |
| Start a registered app there | `B.track()` once per process, then `B.start(app, new_instance=False)`; raises `B.AlreadyOpen` (exit 2, flags in `B.FLAGS`) |
| Only the already-open rule | `B.check_open(app)`; `B.choose(app, use_open=True)` gives the desktop the open copy is on |
| What was started | `B.save()` after starting something, `B.started()`, `B.close(pids, force)`; command `uiagent background list / close` |

Decisions:

- Flags that answer the question: `--use-open` (run in the open app, where it is; never starts one) and `--new-instance`
  (the `new_instance` command line of the app's `profile.json`, else its exe).
- An app stays open on the hidden desktop after a run, passed or failed, and the run prints an `::open` line for it.
- All runs share one hidden desktop, `uiagent`. `UIAGENT_DESKTOP` gives another one: use your own name in tests.
- `run` waits for its child. An engine that outlives its starter needs a detached variant, and from the exe also
  `PYINSTALLER_RESET_ENVIRONMENT=1` in the child's environment (otherwise it uses its parent's unpacked folder).
- The job object of `track` also holds processes such as a provider CLI started by a long-lived process; `save` records
  everything that still runs. Ticket 04 has to decide when an MCP server or engine calls `track`.

Checked with `tests/integration/test_background.py` (4 passed from source, 4 passed with the built exe): the Notepad++
Script twice in a row and the new Eclipse Script `eclipse/new-project-wizard` once, with the foreground window and cursor
sampled every 50 ms; the five reading commands; close. The already-open question and `--use-open` ran against a copy open
on a second hidden desktop, not on the user's own one, so as not to disturb them; the code path is the same.
`--new-instance` was run once by hand with Notepad++. Notepad++'s tab list and unsaved notes were the same afterwards.

Cursor: the person was using the mouse during the runs, so the test only counts moves that came without input. `SetCursorPos`
also fails on the user's desktop from this agent shell, so the check that it fails on the hidden one proves little here.

Not verified: a locked session, `--background` with a Python Script on a real app, the exe on another PC.
