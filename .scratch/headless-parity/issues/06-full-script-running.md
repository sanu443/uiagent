# 06: Full Script running from the terminal

**What to build:** The whole Operator flow without the GUI: list published Scripts, see the Parameter form, preview, run in the background or not, confirm dangerous steps, read the history, and export or import Scripts. Python Scripts can be managed and run too.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background), 02 (The engine starts itself, plus the parity test)

**Status:** done (2026-12-16)

- [x] A published Script can be previewed and run by command with a Parameter file and single overrides; each step is printed as it happens
- [x] Invalid values, dangerous steps and another open Project stop the run before anything happens, with exit 2 or 1 and the flag or field to fix
- [x] Run history can be listed and one run shown with its steps
- [x] Operator Parameter files can be managed by command
- [x] A Script exported by command imports into a clean Studio folder and runs there
- [x] Python Scripts can be listed, read, saved, run and deleted, with their Parameters
- [x] These routes are gone from the parity test's missing list

## Comments

### Commands

- `operator` (`commands/operator.py`): `list`, `show` (steps, Parameter form, Parameter files), `preview`, `run`,
  `history [RUN]`, `export`, `import`. It works on the published revision; `--draft` takes the current one. Operator
  Parameter files are ticket 05's `params --scope operator`; a run takes them with `--set operator/ID`.
- `python` (`commands/python.py`): `list`, `show`, `save`, `params`, `run`, `delete`.

### Decisions later tickets rely on

- **`--background` goes through the engine**: `commands.background_options(c)` and `with run_in_background(ctx, a, data)`
  give any command that runs something the flag, `--new-instance`, the already-open question and the list of apps left
  open. The engine must be on the hidden desktop; one on the user's desktop is exit 1 with `engine stop` as the way out
  (one engine per data folder), also when it is the user's own Studio.
- **No `--use-open` there**: an engine on the hidden desktop can't reach an app on the user's. The question says how to
  run in the open app instead.
- `studio/runs.py` `open_app` is how the engine starts an app (runs, playground chats, Exploration). On the hidden desktop
  it is `background.start`, recorded by the engine's own `track` (ticket 04). The run routes answer 409 `already_open`
  until `new_instance`.
- `run-py` on the hidden desktop tracks what its Script starts; the engine starts it `outside()` its own record. Restarting an app on another Project there closes only
  the copy on that desktop (the old `taskkill /IM` would have hit the user's copy).
- Value order: Parameter file < `--again RUN` < `--params-file` < `--param`. `params.typed` refuses unknown names.

### Fixed on the way

- A Python Script that left a console program open kept its run "running" in Studio until that program ended: the program
  holds the Script's output pipe. The run now ends with the Script.
- Reading a Python Script that isn't there said "[Errno 2]" with a full path; now "no Python Script PATH".

### Checked

- Unit tests on the fake Script app: `test_command_operator.py`, `test_command_python.py`, `test_background.py`.
  `parity_missing/06-script-running.txt` is gone.
- Real apps, `tests/integration/test_operator.py` (`UIAGENT_BACKGROUND=1`), from source and with the built exe: on Notepad++ the whole
  flow (publish, Operator Parameter file, preview, two runs, history, export, import into a clean data folder with its own
  engine, run there), then the already-open question and `--new-instance`; the Eclipse wizard Script; a Python Script
  that leaves an app open. Foreground window and cursor were watched in the Notepad++ flow and the Eclipse run.
- On the code merged with ticket 04, together with `test_background.py`, `test_mcp_background.py` (without the Claude chats) and
  `test_explore_background.py`: 14 passed, 2 skipped, from source and with the exe.
- Notepad++ is a separate instance with its own `-settingsDir`; the user's tabs and notes are compared before and after.
  Before that, this ticket's runs used the user's normal session and left test backups in it, which were deleted by hand.

### Found, not fixed

- `background close` sends `WM_CLOSE` once, to enabled windows only. When a dialog has the main window disabled (Notepad++'s
  "Update Available", from `GUP.exe`), only the dialog closes: exit 2, and a second `close` is needed. The tests failed on
  it; their settings folders now turn the update check off (`npp_settings`), the command is unchanged.

### Not verified

- `--switch` and `--confirm` on a real app (fake app only), and restarting a real app on a Project in the background.
- The already-open copy was on a second hidden desktop, not on the user's own one, as in ticket 01.
- An import on another PC: the clean Studio was a second data folder on this one.
