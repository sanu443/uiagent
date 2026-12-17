# Background runs: apps on a hidden desktop

Read this before changing or reusing `--background`. The code is `uiagent/background.py` (its docstring is the
interface). `grep -rn background uiagent` finds its callers: the commands that take
`--background`, the MCP server, sessions, and the Studio engine with what it starts. Why it exists:
under the default input policy (`no-input`) no action takes the mouse or focus, but the app's own windows still open on the user's screen.

## How it works

A Win32 desktop is a separate set of windows. A process belongs to the desktop it was started on, its children inherit
that, and UI Automation sees only the caller's own desktop. So `--background` starts the same uiagent command again on
the hidden desktop (`run`: `CreateDesktopW`, `CreateProcessW` with `lpDesktop`; same stdio, exit code, folder and
environment) and that process starts and drives the app the normal way. The desktop disappears when the last process
on it ends. Its name is `uiagent`; `UIAGENT_DESKTOP` gives another one, for runs that must not meet.

Windows gives mouse and keyboard only to the desktop on screen, so nothing there can move the cursor or take the focus.
The `keyboard` / `mouse` input policies can't work there: `actions.check_cap` refuses them.

`run` waits for its child. With `tied` (`uiagent tree`) the child also ends when `run`'s process is ended, through a job object:
a caller stops a witness by ending the process it started. Never for a command that starts apps: they would end too. `detach` doesn't: the process it starts (the Studio engine, a session host) outlives its
starter. It gets no console and none of the starter's handles except the desktop's own (else the desktop could vanish
before the new process has a window on it), leaves the starter's job, and the exe unpacks a copy of its own. It is not
one of the apps `save` records.

| Command | With `--background` |
|---|---|
| `uiagent test X --start` | app and run on the hidden desktop |
| `windows`, `snapshot`, `tree`, `find`, `describe`, `menu` | look at the hidden desktop instead of the user's |
| `uiagent run-script X.zip` | run the exported Script in the app already open on the hidden desktop; it starts nothing (`__main__.main`) |
| `uiagent engine start` | the Studio engine there, and with it every app, provider CLI and MCP server it starts. One engine per data folder: an engine already running on another desktop must be stopped first (exit 1) |
| `uiagent operator run`, `python run` | run a Studio Script through that engine; they start it there when none runs |
| `uiagent mcp`, `uiagent mcp-config` | an MCP server there; the config entry that starts one |
| `uiagent background list` / `close [PID…] [--force]` | the apps left running there |

Through the engine's API the same: `background: true` in a session's, a read's or a run's body, and the apps left on the
hidden desktop by the routes of [`studio/backgroundapps.py`](../uiagent/studio/backgroundapps.py) (below, "What a run started").

## The already-open rule

`check_open` / `start`: a window can't move between desktops, and a single-instance app may hand a second start over to
the copy on the user's screen. So when the app has a window on another desktop (a tray-only, invisible one counts) and
none on this one, nothing is started: `AlreadyOpen` (its fact, the desktop, process and pid, is `open_elsewhere`, which the
API's background file runs and Explorations say too), exit 2, printed as `::question …` with the flags that answer:

- `--use-open`: the run happens in the open app, on its desktop. It never starts one there.
- `--new-instance`: start another one in the background, with the command line `new_instance` of the app's
  `profile.json` when it has one (Notepad++: `-multiInst -nosession -settingsDir=${own_settings}`, see below).

The app is recognised by its process or exe name; by window title only when neither is known. An app already running on
the hidden desktop is attached to, as without `--background`. An app started through a URI (`ms-settings:`) is refused:
the shell would open it on the user's desktop.

The engine on the hidden desktop follows the same rule whenever it starts an app (`studio/runs.py` `open_app`: runs,
playground chats, Exploration): the run routes answer 409 `already_open` and `--new-instance` is the flag. A playground
chat whose start command is the profile's `new_instance` (`projects.starts_apart`) counts as that answer: it starts
its own instance beside the user's copy. There is no
`--use-open`: that engine can't reach the user's desktop. Restarting an app on another Project closes only the copy on
the hidden desktop (`close_here`).

**A Script file run through the engine** (`POST /api/runs`, `studio/runfiles.py`) checks the rule before its child starts,
from the target's app (`test`: its `app.json` and the Script's own `app`; `run-script`: the zip's app): with `background`,
the app open on another desktop than the hidden one is a 409 `already_open` until `new_instance` or `use_open` (passed
on as the flags); without it, on an engine on the user's desktop, `runs.guard` asks for `use_open`. A `run-py` file names
no app, so its child asks (exit 2) itself. `run-py --background` re-starts itself on the hidden desktop as `run-script`
does. Cancelling such a run kills the child and its re-start there; an app it started stays (`background list`).

## Which desktop an engine is on

`studio/engine.py` `ensure` starts the engine on the desktop of the command that needs it (`_spawn`): from a terminal that is
the user's desktop, from a process on the hidden desktop (an MCP server with `--background`, a `background.run` child) the
hidden one. A command with `--background` (`background_options`: `operator run`, `script test-run`, `author test-run`,
`python run`; `explore plan|start`; `engine start`) asks for the one on the hidden desktop (`Client.in_background`), starts it
there when none runs, and fails (exit 1, "stop it first") when this data folder's engine runs on the user's desktop. The
engine writes its desktop into `engine.json` (`announce`); `engine status` prints it ("on your desktop" / "on the hidden
desktop"), and `Client.hidden` reads it.

## Jobs never take the user's app

Work an engine does by itself (an Exploration or research job, a Script run through it, a Python Script run) never goes into
the copy of the app the user has open, and never starts the app with the user's own settings, unless the request says so.
Code: `studio/runs.py` `guard`, `own_settings`, `running_here`; `studio/jobs.py` `_asks`, `default_backend`.

| Engine on | App open on the user's desktop | Answer |
|---|---|---|
| the user's desktop | `runs.guard` raises `UsersApp` (an `AlreadyOpen`): 409 `{already_open, user_desktop}`, exit 2 naming `--use-open` (and `--background`) | `use_open` (`--use-open`): work in that copy |
| the hidden desktop | the already-open rule above: 409 `{already_open}`, exit 2 naming `--new-instance` | `new_instance` |

An Exploration also asks before it starts an app that isn't running (`_asks`): it starts it on the playground Project when
the profile has a start command, else with the profile's `new_instance` command line (`runs.own_settings`), unless the
profile says `"shares_user_settings": true` (Excel's `/x`); with neither it is
409 `{no_playground: {warning}}`, exit 2 naming `--real` and `project import APP FOLDER --playground`. `default_backend` applies
the same checks again inside the job (a research job that `app add --research` starts has no route to ask in: it fails with
the reason on its line). A Script run that starts a closed app on the user's desktop still starts it plainly or on its
Project, as the Operator asked (a Test run has its own playground question, studio/repair.py); on the hidden desktop
`background.start` starts it with the profile's `new_instance` command line when it has one (`runs.own_settings`,
ticket 12), never with the user's settings.

`${own_settings}` in a profile command line (`runs.expand`, also for `open_project` and `--new-instance`) is a settings
folder of uiagent's own, `<data folder>\app-settings\<app id>` (`runs.own_settings_dir`), made on first use with the
profile's `own_settings_files`. The bundled profiles (`workspace/apps/*/profile.json`): Notepad++ uses it (`-settingsDir`,
`config.xml` without the update check); Excel is `shares_user_settings`; Eclipse, Windows Notepad and Settings have no
`new_instance`, so an Exploration without a playground asks. Tests: `tests/unit/test_background.py` `test_the_bundled_*`.

Who counts as asking: a command's `--use-open`, `--new-instance`, `--real`; the page's Explore Start asks with a confirm and
sends the same fields (app.js `startJob`); the page's Run and Test buttons always send `use_open`: the user pressed Run in
front of their own app. A chat's agent is not covered by the rule: it reads the app it is attached to, and in `ask` mode
every change waits for the user's Approval (studio/approvals.py). `uiagent test` without `--background` is not an engine's
work and runs in what is open. Limits: [limitations.md](limitations.md#safety).

## An agent in the background (MCP)

`uiagent mcp --background`, or `UIAGENT_MCP_BACKGROUND=1`, is `run` like any command: the process the client started
passes stdio through to the server on the hidden desktop, and that one ends when the client closes or kills it.

- `ui_start` (`registered.py`) finds an app by id or name (Studio's apps, then the workspace's), attaches when it runs
  there, else starts it under the already-open rule. `AlreadyOpen` goes back to the model as a tool error that tells it
  to ask the user; `new_instance=true` is the one answer it can give. `ui_attach(launch=…)` follows the rule too: the
  program is read from the command line (`registered._starts`, also behind `cmd /c start`, a `.lnk`, or a registered
  app's `.cmd`). When it can't be known (a script, PowerShell), nothing starts and the same question is asked; what the
  Windows shell would open on the user's desktop (a URI, `explorer`) is refused.
  An app without an App Model is another question, in the reply: [explore-first.md](app-model/explore-first.md).
- The server calls `track` at the first app it starts and `save` after that app's window is up and when it ends.
- **A Studio chat** has `background: true` (its Tools menu, `author new --background`). Only its MCP server is on the
  hidden desktop (`approvals.mcp_env`); the engine can stay where the user's Studio is. What that engine sees of the app is
  then another desktop's, so the chat is always in `ask` mode and no playground is opened for it. With `uiagent
  engine start --background` both look at the same desktop and a playground chat can be a Sandbox.
- In a chat `ui_start` (one of the tools every new chat has) starts only the chat's app, without approval; `new_instance` needs the user's approval in `ask` mode. So does
  `ui_attach(launch=…)` of anything but that app's bare `.exe`: the request shows the whole command line, and an approval
  holds for that one only. In `sandbox` mode neither starts anything, since a fresh instance may open a real Project.

## What a run started

Who calls `track`: a run, a session process, the MCP server at the first app it starts, and an engine on the hidden desktop when
it starts (`studio/server.py` `main`); `start_or_attach` then calls `save`. A helper such as a provider CLI is started
inside `outside()`, which keeps it out of the record, so `close` never ends it (several threads may be in it at once;
`detach` counts as one of them, so an engine opening a session never takes the permission from a Script file run that is
starting its child at the same moment).

`track()` puts the uiagent process in a Win32 job object, so whatever it starts is known, also through a launcher that
exits. `save()` writes the ones still running to `%LOCALAPPDATA%\uiagent\background\<desktop>\<run>.json`, with
their start time (a reused pid is not ours). `started()` reads that back; `close()` acts on nothing else. Apps stay
open after a run, so the next one attaches quickly; `uiagent test` prints an `::open` line for each, pass or fail.

A Python Script that an engine there runs starts `outside()` it, as `run-py`, which tracks and saves its own apps.

`close` posts `WM_CLOSE`, like a click on X, to the app and the recorded processes it started (a `.cmd` that waits for the
real program). Each window open at that moment is asked once; one that a dialog blocks is asked when the dialog is gone.
An app that then asks something stays open: exit 2, and `--force` ends it.

**Through the engine**: `GET /api/background` (`started()`) and `POST /api/background/close {pids?, force?, timeout?}`
(`studio/backgroundapps.py`; manual: API REFERENCE, "The hidden desktop's apps"), with the same rules: a pid that is not in
`started()` is a 404 and nothing closes (`not_started`); an app still asking something is in `open` of the 200 answer, not
an error. The engine may be on either desktop, so the route calls `close_from_anywhere`: `close` itself on the hidden
desktop, else `uiagent background close --json` started there with `detach` (its answer read from the log file), since
window messages don't cross desktops. The black-box suite cleans up through these routes (`Box.close`).

Unless `force`, the route first asks `in_use` (409 `in_use`, nothing closed) because a click on X can abort a flash: a
running operation on one of the apps (`Operation.pid`; one with no known app, a chat turn or a job counts for every app),
a session whose call on it is in flight or got a 504 that no later call has cleared (`relay.busy`), or an app whose
window does not answer (`hung`: `IsHungAppWindow`). The command `uiagent background close` has no engine to ask and
does not check this.

## Limits

- `windows()` needs a thread per desktop: window handles of another desktop answer nothing (`GetWindowText`,
  `GetWindowThreadProcessId`) to a thread that isn't on it. Window messages don't cross desktops either, so `close`
  runs itself on the hidden one.
- A uiagent killed in the middle of a run may leave an app that isn't recorded yet. `uiagent windows --background` shows it.
- A locked session works (ticket 09: Scripts and chats on Notepad++ and Eclipse). Focus and cursor can't be watched then, so
  the integration tests' `Watch` fails in one.
- Not checked: screenshots, apps that start through COM or a broker process.

## Tests

`tests/unit/test_background.py` (the rule, the record, the commands, with faked desktops).
`tests/unit/test_studio_background.py`: the routes through HTTP on the same fakes (list, close only those, `force`, a pid
uiagent did not start, an engine on the user's desktop closing from the hidden one); `tests/unit/test_run_safety.py`: the
`in_use` refusal.
`tests/unit/test_command_explore.py` (engine on the hidden and on the user's desktop: the questions, `--use-open`, `--real`,
the profile's command line), `test_command_operator.py` and `test_command_python.py` (`..._never_goes_into_the_users_copy_unasked`):
the rule for jobs, with faked desktops. `tests/blackbox/test_users_app.py` (group `users_app`): a Survey with a stand-in "user"
Notepad++ open on the user's desktop leaves it alone.
`tests/integration/test_operator.py` (same variables): `operator` and `python` through a real engine on the hidden
desktop: the Operator's flow on Notepad++ with export into a clean Studio, the question and `--new-instance`, Eclipse.
`tests/integration/test_background.py` (`UIAGENT_BACKGROUND=1`, about 80 s; `UIAGENT_EXE=<path>` runs the built exe):
the Notepad++ Script twice and the Eclipse Script once while the foreground window and cursor are watched, the reading
commands, the question on a copy open on a second hidden desktop, that the hidden desktop has no mouse, a detached process after its
starter is gone, and the engine there with its login console on the user's desktop.
`tests/unit/test_mcp_background.py`: `ui_start`, the config entry and the chat, faked.
`tests/integration/test_mcp_background.py` (same variables): every MCP tool over stdio there on the demo app, and with
`UIAGENT_BACKGROUND_CHAT=1` two short Claude chats on Notepad++ (Claude Code with the config entry; a Studio chat).
`tests/integration/test_explore_background.py` (same variables, about 3 min): a Survey of Notepad++ by an engine there.
`tests/integration/test_agent_made_scripts.py` (same variables, about 6 min): the four Scripts that Claude chats made for Notepad++
and Eclipse (ticket 09), twice each from a fresh start, watched, with the files they leave checked.
