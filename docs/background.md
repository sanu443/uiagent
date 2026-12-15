# Background mode: apps on a hidden desktop

Read this before changing or reusing `--background`. The code is `uiagent/background.py` (its docstring is the
interface); `headless.py` (`uiagent test`), `__main__.py` (the reading commands) and, in an engine that is on the hidden
desktop, Exploration jobs (`studio/jobs.py`, `default_backend`) are its callers. Why it exists:
headless actions never take the mouse or focus, but the app's own windows still open on the user's screen.

## How it works

A Win32 desktop is a separate set of windows. A process belongs to the desktop it was started on, its children inherit
that, and UI Automation sees only the caller's own desktop. So `--background` starts the same uiagent command again on
the hidden desktop (`run`: `CreateDesktopW`, `CreateProcessW` with `lpDesktop`; same stdio, exit code, folder and
environment) and that process starts and drives the app the normal way. The desktop disappears when the last process
on it ends. Its name is `uiagent`; `UIAGENT_DESKTOP` gives another one, for runs that must not meet.

Windows gives mouse and keyboard only to the desktop on screen, so nothing there can move the cursor or take the focus.
The `keyboard` / `mouse` input policies can't work there.

`run` waits for its child. `detach` doesn't: the process it starts (the Studio engine, a session host) outlives its
starter. It gets no console and none of the starter's handles except the desktop's own (else the desktop could vanish
before the new process has a window on it), leaves the starter's job, and the exe unpacks a copy of its own. It is not
one of the apps `save` records.

| Command | With `--background` |
|---|---|
| `uiagent test X --start` | app and run on the hidden desktop |
| `windows`, `snapshot`, `find`, `describe`, `menu` | look at the hidden desktop instead of the user's |
| `uiagent engine start` | the Studio engine there, and with it every app, provider CLI and MCP server it starts. One engine per data folder: an engine already running on another desktop must be stopped first (exit 1) |
| `uiagent operator run`, `python run` | run a Studio Script through that engine; they start it there when none runs |
| `uiagent background list` / `close [PID…] [--force]` | the apps left running there |

## The already-open rule

`check_open` / `start`: a window can't move between desktops, and a single-instance app may hand a second start over to
the copy on the user's screen. So when the app has a window on another desktop (a tray-only, invisible one counts) and
none on this one, nothing is started: `AlreadyOpen`, exit 2, printed as `::question …` with the flags that answer:

- `--use-open`: the run happens in the open app, on its desktop. It never starts one there.
- `--new-instance`: start another one in the background, with the command line `new_instance` of the app's
  `profile.json` when it has one (Notepad++: `-multiInst -nosession`).

The app is recognised by its process or exe name; by window title only when neither is known. An app already running on
the hidden desktop is attached to, as without `--background`. An app started through a URI (`ms-settings:`) is refused:
the shell would open it on the user's desktop.

The engine on the hidden desktop follows the same rule whenever it starts an app (`studio/runs.py` `open_app`: runs,
playground chats, Exploration): the run routes answer 409 `already_open` and `--new-instance` is the flag. There is no
`--use-open`: that engine can't reach the user's desktop. Restarting an app on another Project closes only the copy on
the hidden desktop (`close_here`).

## What a run started

`track()` puts the uiagent process in a Win32 job object, so whatever it starts is known, also through a launcher that
exits. `save()` writes the ones still running to `%LOCALAPPDATA%\uiagent\background\<desktop>\<run>.json`, with
their start time (a reused pid is not ours). `started()` reads that back; `close()` acts on nothing else. Apps stay
open after a run, so the next one attaches quickly; `uiagent test` prints an `::open` line for each, pass or fail.

The engine doesn't `track` itself, or its provider CLIs and MCP servers would count as apps. It starts an app through a
short-lived `uiagent background start` (`start_apart`), which tracks, waits for the app's window and saves. A Python Script
runs as `run-py`, which tracks itself on the hidden desktop.

`close` posts `WM_CLOSE`, like a click on X. An app that then asks something stays open: exit 2, and `--force` ends it.

## Limits

- `windows()` needs a thread per desktop: window handles of another desktop answer nothing (`GetWindowText`,
  `GetWindowThreadProcessId`) to a thread that isn't on it. Window messages don't cross desktops either, so `close`
  runs itself on the hidden one.
- A uiagent killed in the middle of a run may leave an app that isn't recorded yet. `uiagent windows --background` shows it.
- Not checked: a locked session, screenshots, apps that start through COM or a broker process.

## Tests

`tests/unit/test_background.py` (the rule, the record, the commands, with faked desktops).
`tests/integration/test_operator.py` (same variables): `operator` and `python` through a real engine on the hidden
desktop: the Operator's flow on Notepad++ with export into a clean Studio, the question and `--new-instance`, Eclipse.
`tests/integration/test_background.py` (`UIAGENT_BACKGROUND=1`, about 80 s; `UIAGENT_EXE=<path>` runs the built exe):
the Notepad++ Script twice and the Eclipse Script once while the foreground window and cursor are watched, the reading
commands, the question on a copy open on a second hidden desktop, that the hidden desktop has no mouse, a detached process after its
starter is gone, and the engine there with its login console on the user's desktop.
`tests/integration/test_explore_background.py` (same variables, about 3 min): a Survey of Notepad++ by an engine there.
