# UIAGENT(1): agent manual

How an agent (GitHub Copilot, Claude, a script) operates `uiagent.exe` on a Windows PC: download it,
check its version, drive a desktop app through it, and report what went wrong. This file ships next to
the exe in every release. It is the only documentation the work PC needs.

Where the prompt you were given and this manual disagree, the prompt wins.

## NAME

`uiagent.exe`: drives Windows desktop apps through their UI Automation (accessibility) tree. It finds
controls by role, name, AutomationId or label. It does not use screenshots or screen coordinates, and
by default it never moves the mouse, presses keys or takes the focus. One file, no Python, no install.

## SYNOPSIS

```
uiagent.exe --version
uiagent.exe COMMAND [ARGUMENTS]            # every command, option, example and exit code: COMMAND REFERENCE
uiagent.exe COMMAND --help
```

| To | Use | Read |
|---|---|---|
| look at an app's tree | `windows`, `snapshot`, `find`, `describe`, `menu` | COMMANDS |
| drive an app, one command per step | `call`, `session` | CALL |
| let an LLM client drive it over MCP | `mcp-config`, `mcp` | COPILOT |
| run a Script that exists, with no LLM | `test`, `operator run` | COMMANDS |
| make Scripts with or without an LLM, and publish them | `app`, `project`, `chat`, `script`, `params`, `author` | THE WHOLE FLOW |
| keep all of it off the user's screen | `--background`, `background` | BACKGROUND |

`--window` takes a regular expression matched against window titles (`--process NAME.exe` also works).

## QUICKSTART (exact commands, work PC)

For the test loop with a release. You already have the exe and were given a task with it: skip to COMMANDS.

Copy-paste into PowerShell. Downloads the newest exe and this manual, prints the commit, then runs one test.
Nothing here needs sign-in, `gh` or git; `curl.exe` is built into Windows.

```powershell
# 1. Download the exe and the manual into %LOCALAPPDATA%\uiagent\bin (overwrites the old ones).
foreach ($f in 'uiagent.exe','AGENT_MANUAL.md') {
  curl.exe -fL --retry 3 --create-dirs -o "$env:LOCALAPPDATA\uiagent\bin\$f" "https://github.com/sanu443/uiagent/releases/download/test-latest/$f"
}

# 2. Which build is this? Put this commit in the report.
$u = "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe"
& $u --version

# 3a. Run a deterministic Script (no LLM). <app>/<script> is e.g. vflash/open-project.
$p = "$env:LOCALAPPDATA\uiagent\local\params.json"
$opt = @(); if (Test-Path $p) { $opt = @('--params-file', $p) }
& $u test <app>/<script> --start --names-only --goal "<ONE-SENTENCE GOAL>" @opt
"exit=$LASTEXITCODE"      # 0 passed; 1 a step failed; 2 Script or app not found

# 3b. OR let GitHub Copilot drive the app through uiagent's tools, then build the report.
& $u mcp-config --names-only --out "$env:TEMP\uiagent-mcp.json"
copilot -p "<AGENT TASK, see 'The task to give the agent' below>" --additional-mcp-config "@$env:TEMP\uiagent-mcp.json" --disable-builtin-mcps --allow-tool uiagent
& $u report --goal "<ONE-SENTENCE GOAL>"
```

If the exe will not overwrite ("being used by another process"), an old uiagent server is still running; close
it and retry. If a download gives 404, the release is mid-replace: wait two minutes and retry. Read the rest of
this manual before filling in `<app>/<script>` and the goal.

## GET IT

Every release has fixed download URLs. The release `test-latest` always holds the newest test build.

| File | URL |
|---|---|
| The exe (CLI, MCP server and Studio GUI in one file, about 16 MB) | `https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.exe` |
| This manual | `https://github.com/sanu443/uiagent/releases/download/test-latest/AGENT_MANUAL.md` |
| SHA-256 of both | `https://github.com/sanu443/uiagent/releases/download/test-latest/SHA256SUMS.txt` |

The repository is public: no sign-in, no `gh`, no git. `curl.exe` is built into Windows 10 and 11.

The exe alone, one command (PowerShell):

```powershell
curl.exe -fL --retry 3 --create-dirs -o "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe" https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.exe
```

Exe and manual, one line:

```powershell
foreach ($f in 'uiagent.exe','AGENT_MANUAL.md') { curl.exe -fL --retry 3 --create-dirs -o "$env:LOCALAPPDATA\uiagent\bin\$f" "https://github.com/sanu443/uiagent/releases/download/test-latest/$f" }
```

If `curl.exe` is blocked, the same with PowerShell:
`Invoke-WebRequest -UseBasicParsing -OutFile "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe" <URL>`.
With GitHub CLI: `gh release download test-latest -R sanu443/uiagent -p uiagent.exe -p AGENT_MANUAL.md -D "$env:LOCALAPPDATA\uiagent\bin" --clobber`.

A download overwrites the old exe. It fails if the old exe is still running (an MCP server that a Copilot
session started, a Studio window, the engine: `uiagent.exe engine stop`, a session: `uiagent.exe session detach`): close that first (`Get-Process uiagent | Stop-Process` only if you
started it).

Do not build from source on the test PC. The exe is the thing under test.

## CHECK THE VERSION

```
uiagent.exe --version
uiagent 3f2a9c1 Release loop: names-only log mode (exe, built 2026-12-15 14:02 UTC)
```

The short hash is the git commit the exe was built from. Put it in every report. `(+ local changes)`
after the subject means the developer built from uncommitted code (not a normal release).

## LOCAL CONFIGURATION (this PC only, never uploaded)

Project-specific values live in one folder outside any repo and outside the download folder:

```
%LOCALAPPDATA%\uiagent\local\
    redact.txt     terms that must never leave this PC, one per line (read automatically)
    params.json    Parameter values for Scripts, e.g. {"project_file": "D:\\...\\x.vflashpack"} (pass with --params-file)
```

`redact.txt` format: one term per line, `#` starts a comment, `term => <PLACEHOLDER>` picks the
placeholder (default `<PROJECT>`):

```
# my project
ProjectName
VehicleName => <VEHICLE>
EcuName => <ECU>
```

Every log line and every report line goes through it. Matching is case-insensitive, whole words.
`--redact FILE` or `UIAGENT_REDACT_FILE` names another file instead.

## WHAT GETS HIDDEN (three modes)

| Mode | Option | Hides | Use |
|---|---|---|---|
| names-only | `--names-only`, `UIAGENT_LOG_NAMES_ONLY=1` | `redact.txt` terms, secrets | **The work test loop.** Paths, user and host names, versions and the app's UI text stay, so the developer can fix the problem |
| standard | (default) | also paths, user/host names, IPs, IDs, data file names | sharing with someone who must not see the PC's layout |
| strict | `--strict` | also window titles, field values, list items (keeps button and menu words) | very sensitive data |

Secrets are hidden in every mode: GitHub and API tokens (`ghp_…`, `github_pat_…`, `sk-…`), `Bearer …`,
and the value after `password=`, `token:`, `secret=`, `api_key=`, `license key=`. They become `<SECRET>`.

## COMMANDS

### `windows [FILTER]`
Lists top-level windows: process, pid, title. Use it first to find the app's title regex. Exit 0.

### `snapshot --window REGEX [--interactive] [--root SEL]`
Prints the app's UI tree as an outline, one control per line:
`[e12] button "Connect" #btnConnect {disabled}`. Each line without its `[ref]` is a valid selector.
`--interactive` keeps only controls you can act on. Read-only, never changes the app.

### `find --window REGEX SELECTOR`, `describe --window REGEX SELECTOR`
Controls matching a selector, each with its stable selector; `describe` adds its label, siblings,
children and the actions it supports (JSON). Read-only.

### `menu --window REGEX ["File > Open"]`
Reads a native menu bar or a submenu without opening it (JSON). Read-only.

### `test SCRIPT ...`
Runs one Script (a deterministic step list, no LLM) and writes a run log.
- `SCRIPT`: a `script.json`, a Script folder, a `.py` Script, or `<app>/<script>` from the workspace
  carried inside the exe (or `--workspace DIR` / `UIAGENT_WORKSPACE`).
- `--start`: start the app from its `app.json` `exe` if it is not running, else attach.
- `--params-file F`: Parameter values from a JSON object (use `%LOCALAPPDATA%\uiagent\local\params.json`);
  `--param K=V` overrides single values.
- `--goal TEXT`: one sentence, copied into the report. `--timeout S`: seconds a step waits for its
  control (default 10).
- Prints `::start`, one `::step ok|fail <seconds> <text>` per step, `::done PASSED|FAILED`; on failure
  `::expected` / `::found`, then the full failure report. The log path goes to stderr.
- `--background`: start and drive the app on a hidden desktop (see BACKGROUND).
- **Exit codes: 0 passed, 1 a step failed, 2 the Script or the app was not found (load or launch error), or a
  `::question` that a flag answers.**

### `report [LOG] [--goal TEXT]`
The failure report of a run log (default: the newest log in `%LOCALAPPDATA%\uiagent\logs\`). Prints the
report on stdout and `self-check:` lines on stderr for anything that still looks private (in names-only
mode: a `redact.txt` term or a secret). Prints `- Result: PASSED` when the run passed. Exit 0, or 2 if
there is no log.

### `mcp-config [--names-only] [--background] [--out FILE]`
Prints (or writes) the MCP server entry for GitHub Copilot CLI or Claude Code, pointing at this exe, with the run
log on. `--background`: the agent works on the hidden desktop (see BACKGROUND). See COPILOT below; Claude Code takes the
same file: `claude -p "<TASK>" --mcp-config FILE --strict-mcp-config --allowedTools mcp__uiagent`.

### `mcp [--background]`
The MCP server on stdin/stdout (JSON-RPC). An LLM client starts it; a person never runs it by hand.
It writes one run log per server process (`UIAGENT_LOG=off` switches that off).

### `run RECIPE.json`, `run-script X.zip`
Replay a recorded recipe, or a Script exported from Studio. Exit 0 passed, 1 failed, 2 no app.

### Studio from the terminal: `app`, `project`, `explore`, `model`, `engine`, `provider`, `settings`, `chat`, `script`, `params`, `operator`, `python`, `author`
What the Studio GUI does, without it. `uiagent.exe <group> --help` and `uiagent.exe <group> <command> --help` list every
option. They share one background process, the engine: the first command that needs it starts it without a window and
says so on stderr; the next ones use it. Nothing has to be started by hand.

- `--json` after any of these commands prints one JSON object instead of text: `{"ok": true, ...}`,
  `{"ok": false, "error": ...}` or `{"ok": false, "question": ..., "answer": "--flag"}`.
- **Exit codes: 0 done; 1 failed, also wrong usage; 2 a question: nothing was done, run it again with the flag it names.**

```
uiagent.exe app add "Notepad++"                  # finds the program by name; several matches: exit 2, choose with --exe
uiagent.exe app add Editor --exe "C:\Tools\ed.exe" --window "Ed.*"    # --window: regular expression for the title
uiagent.exe app list --json
uiagent.exe app change editor --name "My editor"      # what you leave out stays
uiagent.exe app forget editor                         # its App Model and Scripts stay on disk
uiagent.exe project import editor "D:\work\demo" --playground --follow    # a folder or file the app opens; it is read when open
uiagent.exe explore plan editor --mode survey         # the estimate only; it names the command that starts it
uiagent.exe explore start editor JOB --follow         # runs it and prints its progress
uiagent.exe explore first editor                      # "explore this app first?": the answer; add yes, no or ask to change it
uiagent.exe explore cancel editor JOB                 # from another terminal: stops after the current action
uiagent.exe model show editor                         # counts, Capabilities, pages, and the folder they are in
uiagent.exe model page editor index.md
uiagent.exe model export editor --out editor.zip
uiagent.exe model import editor editor.zip            # says what was added, upgraded and kept
uiagent.exe settings set provider=claude models.claude=opus
uiagent.exe provider status                           # installed? signed in?
uiagent.exe provider login claude                     # opens a console on the user's desktop; the user finishes there
uiagent.exe provider token copilot --env MY_TOKEN     # or pipe it in; never as an argument. It is not shown or logged
uiagent.exe engine status
uiagent.exe engine start --background                 # on the hidden desktop, with every app it starts
uiagent.exe engine stop                               # exit 2 while a Studio window uses it, or the user started it
```

`app add --research` also starts web research (LLM) and a Survey that starts and reads the app; without it nothing runs.

**Exploration.** `--mode general` (the default) uses the LLM to describe what it finds, `survey` only reads the screens,
`research` searches the web with the LLM and then surveys. Limits: `--actions`, `--minutes`, `--depth`. `--yes` starts a
plan without the second command. `follow` and `--follow` exit 1 when the job failed or was cancelled. Jobs are kept
until the engine stops; their reports stay in the App Model's `runs` folder.
**An Exploration opens the app's dialogs and types into their fields** (it never presses OK, Save or Apply). In an app
whose settings apply at once (Notepad++ Preferences) that can change the user's settings: ask first, or give
the app a settings folder of its own.

An app that isn't running is started on its playground Project when the App Model's `profile.json` has a start command.

**Stop the engine when you are done and before replacing the exe** (a running exe cannot be overwritten). If
`engine stop` asks, the user is working in Studio: ask them before `--force`.

**Explore this app first?** uiagent asks this when work starts on an app that has no App Model: at `chat new`, `author new`
(not for a chat about an existing Script) and `call ui_start`. At a terminal you type the answer. With nobody to
answer it is exit 2: **ask the user**, then give the command again with one of the two flags:

- `--explore`: only shows the plan of an Exploration and the command that starts it. Nothing else is done: once the
  Exploration has run, give the command again.
- `--no-explore`: goes on without. The agent works out the steps on the live app, checks each result in the UI tree and
  makes a Script of what worked.

The answer is remembered for that app. `explore first APP` shows it, `explore first APP yes|no|ask` changes it (`ask`
forgets it). Running, testing, importing and saving Scripts never asks.

`author` makes a Script by talking to the LLM in a Studio chat: `author new APP`, `author say "..."`, `author script`,
`author test-run`, `author publish`. It remembers the chat between calls.

`chat`, `script` and `params` do the same and more, with the app and the chat or Script named in each call:

```
uiagent.exe script save editor draft.json             # a new Script from JSON (see SCRIPTS), no LLM; prints its id
uiagent.exe script show editor new-tab --out d.json   # edit d.json, then: script save editor d.json --id new-tab
uiagent.exe script test-run editor new-tab --param name=Demo   # on the playground Project; exit 2 asks first
uiagent.exe script repair editor new-tab RUN          # a failed run (its id was printed) into a new chat
uiagent.exe chat say editor CHAT ""                   # sends it to the agent, which answers with a new revision
uiagent.exe script publish editor new-tab             # refused until a run of the agent's repair has passed
uiagent.exe script revisions editor new-tab           # also: compare editor new-tab 1 2, rollback editor new-tab 1
uiagent.exe params create editor new-tab "Small" --param name=A --default   # a Parameter file; --scope operator: this PC
uiagent.exe params change editor new-tab author/small --param name=B        # what you leave out stays
uiagent.exe chat new editor --for-script --provider claude      # then chat say, show, change, reset, delete
uiagent.exe chat cancel editor CHAT                   # from another terminal: stop the answer in progress (its `say` may then exit 1)
```

`operator` runs the **published** revision of a Script (`--draft`: the current draft):

```
uiagent.exe operator list editor                      # published Scripts and their ids
uiagent.exe operator show editor new-tab              # steps, Parameters (kind, options, required), Parameter files
uiagent.exe operator preview editor new-tab --set operator/mine --param text=Hi     # the filled-in steps; nothing runs
uiagent.exe operator run editor new-tab --set operator/mine --param text=Hi --background     # one line per step
uiagent.exe operator history editor new-tab           # this PC's runs; with a run's id: its values and steps
uiagent.exe operator run editor new-tab --again RUN   # with the values of that run
uiagent.exe operator export editor new-tab --out new-tab.zip       # --chats: also everything said in its chats
uiagent.exe operator import new-tab.zip --app-path "C:\Tools\ed.exe"   # --app-path: only when the app isn't registered
```

- Values: the Parameter file (`--set`, else the default one) < `--again` < `--params-file FILE.json` < `--param`.
- Exit 1, nothing ran: a value is wrong (`name: what is wrong with it`), or the Script is not published.
- Exit 2, nothing ran: dangerous steps (read them, ask the user, then `--confirm`); the app shows another Project
  (`--switch open`, `restart` (loses unsaved work) or `here`); with `--background`, the app is open on the user's desktop.
- Exit 1 after steps were printed: the run failed; `expected` / `found` are under the step.

`--background` needs the engine on the hidden desktop and starts it there. When an engine already runs on the user's
desktop: exit 1; `engine stop`, then repeat. The app stays open afterwards (see BACKGROUND); with that engine, runs
without `--background` happen there too.

`python` manages Python Scripts (`.py` files of an app). A first line
`# uiagent-script: {"title": "Say hello", "group": "Tests", "params": {"who": "World"}}` gives title, group and Parameters:

```
uiagent.exe python save editor hello.py               # exit 2 when the app has that Script: --path replaces it
uiagent.exe python run editor tests/say_hello.py --param who=Ana     # also --params-file, --background
uiagent.exe python params editor tests/say_hello.py --param who=Ana  # change its Parameter file; without options: show
```

### `studio`
The GUI (opens in a window; `--no-window` only serves `http://127.0.0.1:8770`). Running the exe with no
arguments also opens it. Not needed for headless tests. If an engine
is already running, the window opens on that one.

## COMMAND REFERENCE

Every command with its options, what it does and an example. `uiagent.exe <command> --help` explains each option. In a usage
line CAPITALS are your values, `[ ]` is optional, `...` may be repeated.

All command groups from `app` to `author` (not the single commands) also take:
- `--json`: one JSON object on stdout instead of text: `{"ok": true, ...}`, `{"ok": false, "error": ...}` or
  `{"ok": false, "question": ..., "answer": "--flag"}`. For `author` it goes after its command.
- `--url URL`: the engine at that address (not for `call` and `session`, which need none). For `author` it goes before its command.

**Exit codes of every command group: 0 done; 1 failed, also wrong usage; 2 a question: nothing was done. Ask the user
(or decide, if that is yours to decide) and give the command again with the flag it names.**

In the examples `notepad` and `eclipse` are ids from `app list`, `new-tab` is a Script's id from `script list`.

### Single commands

Exit 0: done. `test`, `run`, `run-script`: 0 passed, 1 a step failed, 2 nothing ran (Script or app not found, or a
`::question` that a flag answers). `report`: 2 when there is no log. Reading commands: 1 when no window matches, 2 for wrong usage.

```
windows [FILTER] [--background]
  The top-level windows: process, pid, title. FILTER: part of the title or process.
  uiagent.exe windows notepad --background
snapshot --window REGEX [--process NAME.exe] [--interactive] [--root SELECTOR] [--offscreen] [--max-nodes N] [--background]
  The app's UI tree, one control per line. --interactive: only controls you can act on.
  uiagent.exe snapshot --window "Notepad\+\+" --interactive --background
find SELECTOR --window REGEX [--process NAME.exe] [--background]
  The controls that match, each with a stable selector.
  uiagent.exe find 'button "OK"' --window "Notepad\+\+" --background
describe SELECTOR --window REGEX [--process NAME.exe] [--background]
  One control: label, siblings, children, the actions it supports (JSON).
  uiagent.exe describe "menubar:nth(0)" --process notepad++.exe --background
menu ["PATH"] --window REGEX [--process NAME.exe] [--background]
  A native menu bar, or one submenu, read without opening it (JSON).
  uiagent.exe menu "File" --window "Notepad\+\+" --background
test SCRIPT [--param NAME=VALUE]... [--params-file FILE] [--workspace DIR] [--start] [--names-only | --strict]
     [--redact FILE] [--goal TEXT] [--timeout SECONDS] [--log PATH] [--json] [--background [--use-open | --new-instance]]
  Run one Script without Studio or an LLM and write a run log; on failure it prints the failure report.
  uiagent.exe test notepad-plus-plus/new-tab --start --background --names-only --param text=Hello
report [LOG] [--goal TEXT] [--commit TEXT]
  The failure report of a run log; without LOG, of the newest one.
  uiagent.exe report --goal "Open a project"
mcp-config [--names-only | --strict] [--redact FILE] [--log PATH] [--background] [--out FILE]
  The MCP server entry for Copilot CLI or Claude Code, pointing at this exe.
  uiagent.exe mcp-config --background --out uiagent-mcp.json
mcp [--background]
  The MCP server on stdin/stdout; an LLM client starts it.
  uiagent.exe mcp --background
run RECIPE [--param NAME=VALUE]... [--json]
  Replay a recipe (recorded with ui_recipe_start / ui_recipe_save) in a running app on your desktop.
  uiagent.exe run new-tab.recipe.json --param text=Hello
run-script ZIP [--set NAME] [--param NAME=VALUE]... [--json]
  Run an exported Script in the running app, without Studio.
  uiagent.exe run-script new-tab.uiagent-script.zip --param text=Hello
run-py FILE [ARGUMENTS]...
  Run a Python file with the uiagent package inside the exe.
  uiagent.exe run-py say_hello.py --param who=Ana
studio [--port N] [--no-window]
  The GUI. --no-window: only its server, until it is stopped.
  uiagent.exe studio --port 8771
```

### `background`

Exit 0 done; 1 a PID that uiagent did not start there; 2 an app is still open. See BACKGROUND.

```
background list [--json]
  The apps that uiagent started on the hidden desktop and that still run.
  uiagent.exe background list
background close [PID]... [--force] [--timeout SECONDS] [--json]
  Close them. --force ends one that asks something; its unsaved work is lost.
  uiagent.exe background close --force
```

### `call`

Every MCP tool as a command (see CALL). Each also takes `--args JSON`, `--args "@FILE"` or `--args -` (the arguments as one JSON
object), `--session NAME`, `--background`. `TARGET` is a ref (`e12`) or a selector. Exit 1 also when a check does not hold.

```
call ui_windows [--filter TEXT]
  The top-level windows.
  uiagent.exe call ui_windows --background
call ui_attach [--window REGEX] [--process NAME.exe] [--pid N] [--launch COMMAND] [--new-instance] [--timeout SECONDS]
     [--[no-]explore] [--idle MINUTES]
  Start a session on an open app, or start the app with --launch (its full command line) and attach.
  uiagent.exe call ui_attach --process notepad++.exe --background
call ui_start --app APP [--new-instance] [--[no-]explore] [--idle MINUTES]
  The same for a registered app (its id or name). --new-instance: started with the `new_instance` command of its profile.json.
  uiagent.exe call ui_start --app notepad --new-instance --no-explore --background
call ui_snapshot [--root TARGET] [--interactive-only] [--include-offscreen] [--max-depth N] [--max-nodes N]
  The UI tree with refs, all windows and dialogs of the app.
  uiagent.exe call ui_snapshot --interactive-only
call ui_find --selector SELECTOR [--limit N]
  The controls that match.
  uiagent.exe call ui_find --selector button
call ui_describe --target TARGET
  One control: containers, label, siblings, children, actions, stable selector.
  uiagent.exe call ui_describe --target e12
call ui_act --action ACTION [--target TARGET] [--value TEXT] [--expect JSON] [--window TITLE] [--policy POLICY] [--timeout SECONDS]
  Do something and print what changed. Actions: click, double_click, right_click, set_value, type, keys, select, check, uncheck,
  toggle, expand, collapse, menu, context_menu, close (windows and dialogs only), focus, scroll_into_view, set_range.
  uiagent.exe call ui_act --action menu --value "File > New"
call ui_menu [--path PATH] [--window TITLE]
  Read a native menu without opening it.
  uiagent.exe call ui_menu --path "File"
call ui_wait --target TARGET [--state STATE] [--timeout SECONDS]
  Wait until a control is in a STATE: exists, gone, enabled, disabled, checked, unchecked, selected, expanded, collapsed, focused, visible.
  uiagent.exe call ui_wait --target e12 --state enabled --timeout 20
call ui_verify --checks JSON [--timeout SECONDS]
  Check the tree: [{"target": ..., "state": ...}, ...]. Instead of or next to `state` (as in ui_wait): `name`, `name_contains`, `value`,
  `value_contains`, `value_matches`, `text_contains`, `count`. Exit 1 when one does not hold.
  uiagent.exe call ui_verify --args "@checks.json"
call ui_read --target TARGET
  All the text of a control.
  uiagent.exe call ui_read --target e7
call ui_screenshot [--target TARGET] [--out FILE]
  A PNG of the app or a control; prints the file's path.
  uiagent.exe call ui_screenshot --out app.png
call ui_recipe_start --name NAME
  Record the actions that work from now on.
  uiagent.exe call ui_recipe_start --name new-tab
call ui_recipe_save --path FILE
  Stop recording and write the recipe.
  uiagent.exe call ui_recipe_save --path new-tab.recipe.json
call ui_recipe_run --recipe FILE [--params JSON] [--[no-]stop-on-error]
  Replay a recipe in the attached app.
  uiagent.exe call ui_recipe_run --recipe new-tab.recipe.json
call ui_map [--screen NAME]
  The app's screens as earlier runs saw them; `menus`: the menu tree.
  uiagent.exe call ui_map --screen menus
call ui_explore [--dialogs] [--limit N] [--include REGEX]
  Read the menu tree into that map; --dialogs also opens and cancels dialogs.
  uiagent.exe call ui_explore --dialogs --include "^Search" --limit 5
call ui_goto --screen NAME [--timeout SECONDS]
  Open a screen of the map.
  uiagent.exe call ui_goto --screen Find
call ui_batch --steps JSON [--[no-]stop-on-error]
  Several steps, one report. A step: {"do": ACTION | "wait" | "expect" | "sleep", "target": ..., "value": ..., "expect": [...]}.
  uiagent.exe call ui_batch --args "@steps.json"
call ui_park --[no-]on
  Move the app's windows off the monitors, or back.
  uiagent.exe call ui_park --on
call ui_capability --query TEXT
  Is there a verified Capability for this in the App Model? Does nothing to the app.
  uiagent.exe call ui_capability --query "create a project"
call ui_learn --goal TEXT [--actions N]
  Explore and practise a missing Capability. Needs an LLM (UIAGENT_AGENT) and a Sandbox in the profile; takes minutes.
  uiagent.exe call ui_learn --goal "Create a Java project"
call ui_note_screen --screen TITLE [--purpose TEXT] [--area NAME] [--fields JSON] [--constraints JSON] [--danger JSON]
  Write what a known screen is for into the App Model.
  uiagent.exe call ui_note_screen --screen Find --purpose "Search in the open file"
call ui_note_capability --capability JSON
  Write a Capability (name, goal, params, steps, postcondition) into the App Model.
  uiagent.exe call ui_note_capability --args "@capability.json"
call ui_note_online --topic TEXT [--summary TEXT] [--sources JSON]
  Write what the web says about the app into the App Model.
  uiagent.exe call ui_note_online --topic Sessions --summary "Open files are kept between starts"
call ui_note_project --project NAME --entries JSON
  Write what a Project contains into its profile.
  uiagent.exe call ui_note_project --args "@project.json"
call ui_log --kind KIND --text TEXT [--[no-]ok]
  A note in the run log, KIND: plan, step, finding, or result (with --ok or --no-ok).
  uiagent.exe call ui_log --kind result --ok --text "The tab was closed"
call ui_policy --policy POLICY
  The input policy: headless, keyboard, mouse.
  uiagent.exe call ui_policy --policy headless
```

### `session`

Exit 1: no session of that name.

```
session list
  The sessions of `call`, their apps, and why ended ones ended.
  uiagent.exe session list
session detach [NAME]
  End a session (default: `default`). The app stays open.
  uiagent.exe session detach
```

### `app`

Exit 2 from `add`: several programs have that name; choose one with --exe. None found: exit 1, give its path with --exe.

```
app list
  The registered apps: id, name, program. Its --json also has each app's `model_dir`.
  uiagent.exe app list --json
app find NAME
  The programs on this PC with that name: Start menu, registry, PATH, Store apps; if none has it, an .exe of that name on disk, up
  to three folders below the user's folder, the Program Files folders and the drives.
  uiagent.exe app find eclipse
app add [NAME] [--exe PATH] [--process NAME.exe] [--window REGEX] [--model-dir DIR] [--research]
  Register a program; a path that does not exist gets a warning. --research also starts web research with the LLM and a Survey; without it nothing runs.
  uiagent.exe app add Notepad --exe "C:\Program Files\Notepad++\notepad++.exe" --window " - Notepad\+\+"
app change APP [--name NAME] [--exe PATH] [--process NAME.exe] [--window REGEX] [--model-dir DIR]
  Change what you name; the rest stays.
  uiagent.exe app change notepad --name "Notepad++"
app forget APP
  Remove it from Studio. Its App Model and Scripts stay on disk.
  uiagent.exe app forget notepad
app sample
  Register the Eclipse sample App Model that is in the exe. Its program path is only an example: it does not mean that Eclipse is there.
  uiagent.exe app sample
```

### `project`

Exit 1 with --follow: the reading failed.

```
project list APP
  The app's Projects; * marks the playground.
  uiagent.exe project list eclipse
project import APP PATH [--name NAME] [--playground] [--follow]
  Register an existing folder or file that the app opens. --playground: the one that chats and Test runs may change freely. It also
  starts reading the Project in the app; that job does not start the app, so with the app closed it fails, which does no harm.
  uiagent.exe project import eclipse "D:\work\test-workspace" --playground
project show APP PROJECT
  Its Scripts and what was read in it.
  uiagent.exe project show eclipse test-workspace
project change APP PROJECT [--name NAME] [--[no-]playground]
  Rename it, or make it the playground.
  uiagent.exe project change eclipse test-workspace --playground
project explore APP PROJECT [--follow]
  Read its lists again in the running app. Changes nothing, no LLM.
  uiagent.exe project explore eclipse test-workspace --follow
project forget APP PROJECT
  Remove it from Studio. Its files stay.
  uiagent.exe project forget eclipse test-workspace
```

### `explore`

Exit 1 from `follow` and --follow: the job failed or was cancelled.

```
explore plan APP [--mode general|survey|research] [--actions N] [--minutes N] [--depth N] [--yes] [--follow] [--new-instance]
  Estimate an Exploration and print the command that starts it; --yes starts it at once.
  uiagent.exe explore plan notepad --mode survey --actions 10 --yes --follow
explore first APP [yes|no|ask]
  The answer to "explore this app first?": show it, or set it.
  uiagent.exe explore first notepad no
explore start APP JOB [--follow] [--new-instance]
  Run a plan.
  uiagent.exe explore start notepad 1f2e3d --follow
explore list APP
  Its plans and jobs, newest first.
  uiagent.exe explore list notepad
explore show APP JOB
  One job with its report.
  uiagent.exe explore show notepad 1f2e3d
explore follow APP JOB
  Print a running job's progress until it ends.
  uiagent.exe explore follow notepad 1f2e3d
explore cancel APP JOB
  Drop a plan, or stop a job after its current action.
  uiagent.exe explore cancel notepad 1f2e3d
```

### `model`

Exit 1: no such page, or the file to write exists (--overwrite).

```
model show APP
  What is known about the app: counts, Capabilities, pages, and the folder it is in.
  uiagent.exe model show notepad
model page APP PATH
  One page; index.md leads to the others.
  uiagent.exe model page notepad index.md
model export APP [--out FILE] [--overwrite]
  The App Model as one zip.
  uiagent.exe model export notepad --out notepad-model.zip
model import APP FILE
  Merge an exported one into this one.
  uiagent.exe model import notepad notepad-model.zip
```

### `engine`

Exit 1 from `start --background`: one already runs on the user's desktop (stop it first). Exit 2 from `stop`: a Studio window
uses it, or the user started it.

```
engine status
  Does it run, where, for which data folder?
  uiagent.exe engine status
engine start [--background]
  Start it without a window. --background: on the hidden desktop, with every app it starts.
  uiagent.exe engine start --background
engine stop [--force]
  End it. --force: also the chats and runs in it.
  uiagent.exe engine stop
```

### `provider`

PROVIDER is `claude` or `copilot`. `status` is exit 0 also for `not installed` and `signed out`: read what it says. Exit 1: the CLI
could not do it.

```
provider status [PROVIDER] [--deep]
  Installed? Signed in? --deep (Copilot): prove it by opening a session.
  uiagent.exe provider status claude
provider login PROVIDER [--host URL]
  Open the CLI's sign-in in a console on the user's desktop; the user finishes it.
  uiagent.exe provider login copilot --host https://ORG.ghe.com
provider token copilot [--env NAME] [--host URL]
  Sign in with a token from an environment variable or stdin, never as an argument.
  uiagent.exe provider token copilot --env MY_TOKEN
provider logout PROVIDER
  Sign the CLI out on this PC, also for other programs that use it. Only when the user asks.
  uiagent.exe provider logout copilot
provider models PROVIDER
  The models the account may use.
  uiagent.exe provider models claude
```

### `settings`

Exit 1: no such setting, or a wrong value; nothing was changed.

```
settings show
  All settings. The provider is `copilot` until you change it.
  uiagent.exe settings show
settings set KEY=VALUE...
  Change some: provider, models.claude, models.copilot, tools, docs_root, ...
  uiagent.exe settings set provider=claude models.claude=sonnet
settings tools
  The tools a chat can have: which read, learn or act.
  uiagent.exe settings tools
```

### `chat`

Exit 1 from `say`: the turn ended in an error (its text says which). Exit 2 from `new`: "explore this app first?".

```
chat list APP [--script SCRIPT]
  The app's chats, or those about one Script.
  uiagent.exe chat list notepad --script new-tab
chat new APP [--script SCRIPT | --project PROJECT | --playground] [--for-script] [--title TEXT] [--provider claude|copilot]
     [--model NAME] [--tools all|read|none|NAMES] [--[no-]background] [--[no-]explore]
  Start a chat; prints its id. --playground, --project, --script and --for-script give it the tools that act.
  uiagent.exe chat new notepad --playground --provider claude --background --no-explore
chat show APP CHAT
  Everything said in it, and a failed run that waits to be sent.
  uiagent.exe chat show notepad 4c1ba3d44b3b
chat say APP CHAT TEXT
  Send a message and print the answer as it comes. "" sends the failed run that waits.
  uiagent.exe chat say notepad 4c1ba3d44b3b "Make a Script that opens a new tab and types a text"
chat change APP CHAT [--title TEXT] [--provider claude|copilot] [--model NAME] [--tools all|read|none|NAMES] [--[no-]background]
  Change what you name.
  uiagent.exe chat change notepad 4c1ba3d44b3b --model sonnet
chat cancel APP CHAT
  Stop the answer in progress (from another terminal).
  uiagent.exe chat cancel notepad 4c1ba3d44b3b
chat reset APP CHAT
  A fresh conversation that is told what was said.
  uiagent.exe chat reset notepad 4c1ba3d44b3b
chat delete APP CHAT
  Delete it.
  uiagent.exe chat delete notepad 4c1ba3d44b3b
```

### `script`

Exit 1 from `test-run`: the run failed. Exit 2 from `test-run`: dangerous steps (--confirm), no playground or a real Project
(--real), another Project is open (--switch), with --background the app is open on the user's desktop (--new-instance). `publish` is refused (1) until a run of an agent's repair has passed.

```
script list APP
  Its Scripts: id, title, revision, published or not.
  uiagent.exe script list notepad
script show APP SCRIPT [--revision N] [--out FILE]
  The steps in plain words, or with --out the JSON, to edit and save again.
  uiagent.exe script show notepad new-tab --out new-tab.json
script code APP SCRIPT [--out FILE]
  The Script as Python.
  uiagent.exe script code notepad new-tab --out new_tab.py
script save APP FILE [--id SCRIPT]
  A new Script from JSON (see SCRIPTS), no LLM; prints its id. --id: the next revision of that one.
  uiagent.exe script save notepad new-tab.json --id new-tab
script delete APP SCRIPT
  Delete it with its revisions.
  uiagent.exe script delete notepad new-tab
script revisions APP SCRIPT
  Every saved version and where it came from.
  uiagent.exe script revisions notepad new-tab
script compare APP SCRIPT A [B]
  What changed from revision A to B (default: the draft).
  uiagent.exe script compare notepad new-tab 1 2
script rollback APP SCRIPT N
  Save revision N again as the newest.
  uiagent.exe script rollback notepad new-tab 1
script publish APP SCRIPT [--revision N]
  Make the draft, or revision N, the one `operator` runs.
  uiagent.exe script publish notepad new-tab
script test-run APP SCRIPT [--param NAME=VALUE]... [--set SCOPE/ID] [--project PROJECT] [--confirm] [--real]
     [--switch open|restart|here] [--background [--new-instance]]
  Run the draft on the playground Project, step by step; prints the run's id.
  uiagent.exe script test-run notepad new-tab --param text=Hello
script repair APP SCRIPT RUN [--provider claude|copilot]
  Put a failed run into a new chat, set up like the Script's last chat; then `chat say APP CHAT ""`. Needs an App Model.
  uiagent.exe script repair notepad new-tab 20261216-013220-521 --provider claude
```

### `params`

SCOPE/ID as `params list` shows it: `author/...` ships with the Script, `operator/...` stays on this PC. Exit 1: a wrong value.

```
params list APP SCRIPT
  The Script's Parameter files with their values.
  uiagent.exe params list notepad new-tab
params create APP SCRIPT NAME [--scope author|operator] [--param NAME=VALUE]... [--file FILE] [--default]
  A new one. --default: the one runs start from.
  uiagent.exe params create notepad new-tab Small --param text=Hi --default
params change APP SCRIPT SCOPE/ID [--name NAME] [--param NAME=VALUE]... [--file FILE] [--unset NAME]... [--default] [--default-here]
  Change what you name.
  uiagent.exe params change notepad new-tab author/small --param text=Hey
params delete APP SCRIPT SCOPE/ID
  Delete it.
  uiagent.exe params delete notepad new-tab author/small
```

### `operator`

Exit 1 from `run`: a value is wrong, the Script is not published (nothing ran), or a step failed. Exit 2: dangerous steps
(--confirm), another Project is open (--switch), or the app is open on the user's desktop (--new-instance).

```
operator list APP
  The published Scripts.
  uiagent.exe operator list notepad
operator show APP SCRIPT [--draft] [--set SCOPE/ID] [--project PROJECT]
  Steps, Parameters (kind, options, required) and Parameter files.
  uiagent.exe operator show notepad new-tab
operator preview APP SCRIPT [--draft] [--set SCOPE/ID] [--project PROJECT] [--again RUN] [--params-file FILE] [--param NAME=VALUE]...
  The steps with the values filled in, and what would stop the run. Nothing runs.
  uiagent.exe operator preview notepad new-tab --param text=Hi
operator run APP SCRIPT [--draft] [--set SCOPE/ID] [--project PROJECT] [--again RUN] [--params-file FILE] [--param NAME=VALUE]...
     [--confirm] [--switch open|restart|here] [--background] [--new-instance]
  Run it, one line per step; starts the app when needed.
  uiagent.exe operator run notepad new-tab --param text=Hi --background
operator history APP SCRIPT [RUN]
  This PC's runs, or one of them with its values and steps.
  uiagent.exe operator history notepad new-tab
operator export APP SCRIPT [--out FILE] [--overwrite] [--revision N|draft] [--chats]
  The Script as one zip for another PC.
  uiagent.exe operator export notepad new-tab --out new-tab.zip
operator import ZIP [--app APP] [--app-path EXE] [--project-path PATH]
  Add an exported Script.
  uiagent.exe operator import new-tab.zip --app notepad
```

### `python`

PATH as `python list` shows it. Exit 1 from `run`: the Script failed. Exit 2 from `save`: the app has that Script (--path replaces it).

```
python list APP
  The app's Python Scripts.
  uiagent.exe python list notepad
python show APP PATH
  Print its code.
  uiagent.exe python show notepad tests/say_hello.py
python save APP FILE [--path PATH] [--title TEXT] [--group TEXT] [--status TEXT] [--description TEXT]
  Add a .py file, or replace one with --path.
  uiagent.exe python save notepad hello.py --path tests/say_hello.py
python params APP PATH [--params-file FILE] [--param NAME=VALUE]...
  Its values; with options, change them.
  uiagent.exe python params notepad tests/say_hello.py --param who=Ana
python run APP PATH [--params-file FILE] [--param NAME=VALUE]... [--background] [--new-instance]
  Run it and print its output.
  uiagent.exe python run notepad tests/say_hello.py --background
python delete APP PATH
  Delete it with its values.
  uiagent.exe python delete notepad tests/say_hello.py
```

### `author`

The chat and Script commands for one current chat, remembered between calls (`--state FILE` before the command: in that file).
`approvals`, `approve` and `deny` exist only here: for a chat of `chat new`, first `author use CHAT --app APP`.
Exit codes as `chat` and `script`.

```
author apps
  The registered apps.
  uiagent.exe author apps
author projects [APP]
  The app's Projects; * marks the playground.
  uiagent.exe author projects notepad
author new APP [--playground | --project PROJECT] [--script SCRIPT] [--provider claude|copilot] [--model NAME] [--background]
     [--[no-]explore]
  Start a chat that makes or changes a Script; it becomes the current one.
  uiagent.exe author new notepad --playground --provider claude --background --no-explore
author use CHAT [--app APP]
  Make this chat the current one.
  uiagent.exe author use 4c1ba3d44b3b --app notepad
author say TEXT
  Send a message and print the answer, Script drafts and approval requests.
  uiagent.exe author say "Make a Script that opens a new tab"
author approvals
  What the agent was refused and asks for: a chat that does not work on the playground needs a yes for each change.
  uiagent.exe author approvals
author approve [REQUEST]
  Allow that action once; then `author say "Approved, go on"`.
  uiagent.exe author approve
author deny [REQUEST]
  Refuse it.
  uiagent.exe author deny
author script [--code]
  The current Script in plain words, or as Python.
  uiagent.exe author script
author test-run [--param NAME=VALUE]... [--set SCOPE/ID] [--confirm] [--real] [--switch open|restart|here]
     [--background [--new-instance]]
  Run its draft, as `script test-run`.
  uiagent.exe author test-run --param text=Hi
author publish [--revision N]
  Publish it, as `script publish`.
  uiagent.exe author publish
author status
  Which app, chat and Script are current.
  uiagent.exe author status
```

## THE WHOLE FLOW (from an app to a published Script)

`$u` is the exe. Every step works in the background: nothing appears on the user's screen.

```powershell
& $u engine start --background                                   # first, so that all it starts is on the hidden desktop
& $u settings set provider=claude                                # the LLM of chats: claude or copilot. New: copilot
& $u provider status claude                                      # installed? signed in?
& $u app add Notepad --exe "C:\...\notepad++.exe" --window " - Notepad\+\+"     # prints the id: notepad
& $u app list --json                                             # its model_dir: where profile.json goes (below)
& $u project import notepad "D:\work\playground" --playground    # an existing folder that they may change
& $u chat new notepad --playground --background --no-explore     # prints the chat's id
& $u chat say notepad CHAT "Make a Script that ... Try the steps on the app first. Parameters: ..."
& $u script show notepad SCRIPT                                  # the id was printed as "Script draft saved"
& $u background close                                            # a Test run from a closed app proves the most
& $u script test-run notepad SCRIPT --param text=Hello           # no LLM. Exit 0: PASSED
& $u script publish notepad SCRIPT
& $u operator run notepad SCRIPT --param text=Again --background
& $u background close                                            # when you are done; exit 2: look, then --force
& $u engine stop
```

- A turn of `chat say` that drives the app takes one to five minutes: give the command a long timeout. Say exactly what the result
  must be and what to leave as it was. No draft in the answer, or `The Script in this answer was not saved`: tell the agent what was
  said, in the same chat.
- PowerShell fills in `$...` and `${...}` inside double quotes. Put a message that contains them in single quotes: `'... ${text} ...'`.
- The chat's agent has uiagent's tools and can read files in the app's App Model and documentation folders; it can't write files
  or run programs.
- A step that could lose or overwrite something is "dangerous", also when that is the point (answering No to "Save?"): `test-run` and
  `operator run` then exit 2 and list those steps. Read them, then give the command again with `--confirm`.
- A Script can also be written by hand, without an LLM: drive the app with `call` until each step works, put the steps in a JSON
  file (SCRIPTS), then `script save`, `test-run`, `publish`.
- A failed Test run leaves the app where it stopped, perhaps with a dialog open: `background close`, if needed `--force`, then run again.

### `profile.json`: how the app is started

Without it an app is started plainly: with the user's own session or settings, or with a question such as Eclipse's workspace
launcher. To start it on data of its own, write `profile.json` (UTF-8) into the app's `model_dir` before the first start:

```json
{"open_project": ["${app_exe}", "-data", "${project}", "-nosplash"],
 "new_instance": ["${app_exe}", "-data", "D:\\work\\playground", "-nosplash"]}
```

- `open_project`: the command line that opens the app on a Project; `${project}` is the Project's path. Chats, Test runs and
  Explorations on the playground start a closed app with it.
- `new_instance`: the command line of a second, separate instance, for `--new-instance`. Also used for the playground when
  there is no `open_project`.
- Both are lists: the program and each argument as its own string. `${app_exe}` is the registered program.
- Eclipse: the example above; the workspace is the Project. Its first start on a new workspace shows a Welcome page.
- Notepad++: `["${app_exe}", "-multiInst", "-nosession", "-settingsDir=D:\\work\\npp-settings"]` as `new_instance`. The folder must
  exist. A new one looks for updates: `<NotepadPlus><GUIConfigs><GUIConfig name="noUpdate">yes</GUIConfig></GUIConfigs></NotepadPlus>` in
  its `config.xml` turns that off.

`call ui_start --app APP --new-instance --background` uses `new_instance`; without `--new-instance` it starts the app plainly. An
app that isn't registered, in PowerShell: `call ui_attach --launch '"C:\...\app.exe" ARGUMENTS' --background`. Name the `.exe`:
with a script, a shortcut or PowerShell in its place uiagent can't tell which app starts, and asks (exit 2, `--new-instance`).

## WITHOUT CLAUDE OR COPILOT CLI

Only these need an LLM. Without the CLI each says which one is missing, as does `provider status`:

- `chat say`, `author say`: exit 1.
- `explore plan APP` (mode `general`): becomes a Survey, and the plan says so. `--mode research` and `app add --research`: the web
  research is reported as failed, then the Survey runs.
- `call ui_learn`.

Everything else works: Surveys, making a Script from JSON, Test runs, Publish, `operator`, `call` and the MCP server.

## CALL (drive an app step by step, without MCP)

Every MCP tool (see "The MCP tools" below) is a command with the same name, arguments and result. The attachment and the
`[e12]` refs last from one command to the next.

```powershell
& $u call ui_attach --window "Notepad" --background      # or --process X.exe, --pid N; --launch "C:\...\app.exe" starts it
& $u call ui_start --app notepad-plus-plus --background  # or this: starts (or attaches to) a registered app
& $u call ui_snapshot --interactive-only                 # [e12] button "OK" ...
& $u call ui_act --action click --target e12             # prints what changed
& $u call ui_act --action type --target e7 --value "some text"
& $u call ui_wait --target e12 --state enabled --timeout 20
& $u call ui_verify --args "@checks.json"                # {"checks": [{"target": "e7", "value": "some text"}]}
& $u session detach                                      # when you are done; the app stays open
```

- `call --help` lists the tools, `call TOOL --help` their arguments: `max_nodes` is `--max-nodes`, a switch is
  `--interactive-only` / `--no-interactive-only`. Selectors and JSON contain quotes that PowerShell may remove: put the
  arguments in a file as one JSON object and give `--args "@FILE"`, or pipe it in with `--args -`. A value that starts
  with `-` needs `=`: `--value=-5`.
- **Exit codes: 0 done; 1 the tool failed, a check does not hold (its result is still printed), or the session is over;
  2 a question with the flag that answers it.** `--json`: `{"ok": true, "result": ...}` or `{"ok": false, "error": ...}`.
- `ui_screenshot` writes a PNG (`--out FILE`) and prints its path.
- `--session NAME` (default `default`): one name per app to work on several at once. `session list` shows them.
- `--background`: the app is (or with `--launch` is started) on the hidden desktop, see BACKGROUND. It counts at
  `ui_attach` / `ui_start`; later commands only need the session's name. Open on the user's desktop already: exit 2; ask the user.
- `ui_start` of an app without an App Model is exit 2 until the user answered "explore this app first?" (`--explore` /
  `--no-explore`, see "Explore this app first?" above).
- The session ends by itself when the app closes or after 120 minutes without a command (`ui_attach --idle MINUTES`). The
  next command then exits 1 and says why: attach again and take a new snapshot, old refs are gone.
- A command that does not come back (the app does not answer): stop it, then `session detach` ends the session.
- The input policy is headless, as over MCP; `ui_policy` can't go above `UIAGENT_MAX_POLICY`. The calls are in the run
  log, so `call ui_log` and `report` work too.
- A running session keeps the exe in use: detach all before you replace it.

## BACKGROUND (the app never shows on the user's screen)

```
uiagent.exe test notepad-plus-plus/new-tab --start --background
uiagent.exe windows --background
uiagent.exe snapshot --window "Notepad" --interactive --background
uiagent.exe background list
uiagent.exe background close
```

`--background` starts and drives the app on a separate hidden desktop: no window appears, the focus and the mouse stay
with the user, who can keep working. The reading commands need it too to see an app that runs there.

- **The app stays open there after the run**, passed or failed. Each one is printed:
  `::open notepad++.exe (pid 1234) still runs in the background; ...`. The next `--background` run uses it.
- **`background close`** closes what uiagent started there and nothing else (a PID: only that one). Exit 0 closed,
  1 that PID is not one of them, 2 an app is still open, usually because it asks about unsaved work. Look with
  `snapshot --background`; `--force` ends it and loses that work. Always close when you are done. After a failed
  run a dialog may still be open: `close` may then need a second try or `--force`.
- **The app is already open on the user's desktop:** nothing is started, `::question ...`, exit 2. Ask the user, then
  close it yourself only if they say so, or repeat the command with one flag: `--use-open` runs the Script in the open
  app, where the user sees it; `--new-instance` starts a second one in the background (an app that allows only one may
  hand that over to the open one, on the user's screen).
- **An LLM in the background:** `mcp-config --background` (or `mcp --background` in a client's config). The agent starts
  the app with the tool `ui_start` (`{"app": "notepad-plus-plus"}`: an app of the workspace or of `app list`). An app the
  user has open is a question here too: the tool refuses and the agent has to ask. In Studio: a chat's Tools menu, **In the
  background**, `chat new APP --background`, or `author new APP --background`. Afterwards `background list` / `close` as for a run.
- `engine start --background` puts the whole Studio engine there. A chat in the background needs that only to work freely
  on a playground Project; otherwise each state-changing action waits for the user's approval.
- Apps that start through a URI (`ms-settings:`) can't run in the background. The input policies `keyboard` and
  `mouse` don't work there.

## SELECTORS

| Selector | Matches |
|---|---|
| `button "Finish"` | role and exact name (`&` mnemonics ignored) |
| `edit#projectName` | role and AutomationId |
| `edit[label="Project name"]` | the input labelled by that text |
| `[name*="flash"]` `[name^="New"]` `[name$="..."]` `[name~="^v\d+"]` | contains, prefix, suffix, regex (case-insensitive) |
| `window "Options" >> checkbox "Verify"` | descendant |
| `menubar > menuitem "File"` | direct child |
| `listitem:nth(0)` `:last` `:enabled` `:disabled` `:checked` `:visible` `:expanded` `:selected` | pseudos |

Attributes: `name id class value role help label text title accel`. Prefer AutomationId, then role +
name, then `label=`; use `:nth` only when nothing else is unique.

## SCRIPTS (deterministic step lists)

```json
{"title": "Open a project", "app": {"window": "vFlash", "process": "vFlash.exe"},
 "params": [{"name": "project_file", "label": "Project file", "kind": "file"}],
 "steps": [{"do": "menu", "value": "File > Open..."},
           {"do": "wait", "target": "window \"Open\""},
           {"do": "type", "target": "window \"Open\" >> edit[label=\"File name:\"]", "value": "${project_file}\n"},
           {"do": "wait", "target": "window \"Open\"", "state": "gone"}],
 "postcondition": [{"target": "button \"Start\"", "state": "enabled"}]}
```

Step kinds: `click`, `set_value`, `type` (keystrokes posted to the control's window: `\n` Enter, `\t` Tab,
`{F12}`), `keys` (`"down enter"`), `select`, `toggle`, `check`, `uncheck`, `expand`, `close`, `menu`
(`value`: `File > Open...`), `context_menu`, `wait`, `expect`. States: `exists`, `gone`, `enabled`,
`disabled`, `checked`, `unchecked`, `selected`, `expanded`, `collapsed`. `${name}` is a Parameter. A Script stops at the first failed step.
The example is illustrative: the real control names come from `snapshot`. The checks of a Script (`expect`, `wait`, `postcondition`) take the keys of
`ui_verify` (`count`, `name`, `value_contains`, ...); a key or state uiagent doesn't know is refused when the Script is saved. The conditions of `postcondition` are checked last and shown as steps of the run.

Some text areas have no name of their own (Notepad++'s editor is `pane [class="Scintilla"]`): the text they hold is shown as their
name. `type` into them works, `set_value` does not. To check the text: `pane[class="Scintilla"][name="..."]`. Windows leaves a single
`&` out of that name (`a&b` shows as `ab`), though the app holds it: test with a text without `&`.

## COPILOT: THE LLM ON THE WORK PC

At work the LLM is GitHub Copilot (the company's enterprise subscription). uiagent has no API key of its
own: Copilot runs the model and calls uiagent's tools over MCP.

### Sign in (once per PC)

GitHub Copilot CLI (`copilot`) keeps its own sign-in in the Windows credential store.

```
copilot --version                       # installed?
copilot login                           # browser / device-code sign-in with the company GitHub account
copilot login --host https://ORG.ghe.com   # only for a GitHub data-residency (ghe.com) enterprise
```

No browser possible: `copilot login --with-token` reads a fine-grained personal access token with the
"Copilot Requests" permission from stdin; or set `COPILOT_GITHUB_TOKEN` for one session. Never paste a
token into a report, a prompt or a file in a repo. `uiagent.exe studio` shows the sign-in state
(Settings) and can start the same login; from the terminal: `uiagent.exe provider status` and `provider login copilot`.

If Copilot CLI is not installed and winget is blocked, ask the person; do not install software on your
own. (Copilot CLI's install options and flags change; check `copilot --help` and GitHub's Copilot CLI
documentation on the PC rather than guessing.) The organisation must allow "MCP servers in Copilot".

### Way 1: Copilot CLI drives the app

```powershell
$u = "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe"
& $u mcp-config --names-only --out "$env:TEMP\uiagent-mcp.json"
copilot -p "<TASK>" --additional-mcp-config "@$env:TEMP\uiagent-mcp.json" --disable-builtin-mcps --allow-tool uiagent
& $u report --goal "<TEST GOAL>"
```

Judge the run by `report`, not by Copilot's chat answer.

### Way 2: Copilot Chat in VS Code (agent mode)

`.vscode/mcp.json` in any folder you open (fix the path):

```json
{"servers": {"uiagent": {"type": "stdio",
  "command": "C:\\Users\\YOU\\AppData\\Local\\uiagent\\bin\\uiagent.exe", "args": ["mcp"],
  "env": {"UIAGENT_LOG_NAMES_ONLY": "1"}}}}
```

Start the server from the MCP view, open Copilot Chat in Agent mode and give it the task. Then run
`uiagent.exe report`. Restart the server after downloading a new exe.

### Way 3: Studio's own chat

`uiagent.exe studio`, Settings: provider Copilot, sign in. A chat there drives the app with the same tools.

### The MCP tools (what the model sees)

`ui_windows`, `ui_attach` (window regex / process / pid), `ui_start` (a registered app), `ui_snapshot`, `ui_find`, `ui_describe`,
`ui_act` (`click`, `set_value`, `select`, `check`, `uncheck`, `toggle`, `expand`, `collapse`, `menu`,
`context_menu`, `type`, `keys`, `close`, …; optional `expect`), `ui_menu`, `ui_wait`, `ui_verify`,
`ui_read`, `ui_batch`, `ui_map`, `ui_goto`, `ui_log` (the agent's notes into the run log),
`ui_policy` (`headless` default; `keyboard`, `mouse` for controls with no pattern), `ui_screenshot`
(last resort, never logged).

When `ui_start` or `ui_attach` answers with `app_model`, the app has no App Model: the agent has to ask the user whether to
explore it first, and records the answer with `explore=true` or `false` on that tool. It is remembered per app. `ui_explore`
and `ui_learn` are refused until the answer is yes.

`ui_start` with `new_instance=true` uses `new_instance` of the app's `profile.json`: the way to get an instance with its own data.
Use it when the task asks for a separate instance; else ask the user first when the app is already open.

An MCP server stays attached until its client ends it or attaches to another app; there is nothing to detach. `background close` closes
the apps it started on the hidden desktop.

### The task to give the agent (template)

```
Use only the uiagent tools. Attach to the window matching <TITLE REGEX> (ui_attach), then reach this goal:
<TEST GOAL>. Call ui_log(kind=plan) first, ui_log(kind=step) before each attempt, ui_log(kind=finding)
for what you learn about the app, and end with ui_log(kind=result, ok=true|false, text=why).
Never press a control that writes to a device or deletes data (Flash, Program, Download, Start flashing,
Delete, Erase and the like) unless the goal asks for exactly that. Give up after 40 tool calls without
progress and log the result as ok=false.
```

## TYPICAL FLOWS

1. **Look before acting.** `windows`, then `snapshot --window REGEX --interactive`. Read-only. To go on step by step: CALL.
2. **Run a Script.** `test <script> --start --names-only --params-file "%LOCALAPPDATA%\uiagent\local\params.json" --goal "…"`.
   Exit 0 = passed. Else the report is already printed.
3. **Let Copilot try a goal.** COPILOT, Way 1 or 2, then `report`.
4. **Report.** See FAILURE REPORT.

Before a run: the app closed or in its start state, no leftover dialogs. After a run: close what you
opened (`ui_act close`, or the app's own Exit), unless the person asked to keep it.

## RUN LOGS

`%LOCALAPPDATA%\uiagent\logs\*.jsonl`, one JSON object per line, sanitized as it is written. Kinds:
`run.start` (target, goal, commit, mode), `script.step` (index, text, ok, seconds; a failure adds
expected, found, change, screen), `mcp.call` (tool, args, ok, seconds, result; a failure adds `screen`:
the controls on screen at that moment), `agent.plan|step|finding|result`, `run.error` (stage
load / launch / run). `UIAGENT_LOG=<file or folder>` moves it. Read logs only through `report`.

## FAILURE REPORT

`test` prints it on failure; `report` builds it from any log. Its fields:

```
# Failure report
- Commit: <from the exe>          - Test goal:
- Failed stage: GUI step N of M / launch / load / agent run
- Expected:   - Actual:   - Error type:   - Sanitized error message:
- Likely cause: <…>               <- you write this
- What the screen looked like: <…> <- you write this if it says <…>
## What changed during the failed step
## The agent's own notes          (agent runs)
## MCP tool calls                 (agent runs: last 15)
## Controls on screen at the failure (up to 60 lines)
```

Do not rewrite fields uiagent filled. Add, below the report, what only you know: the download and
version step, anything the manual got wrong or left out ("the manual says X, the app did Y"; a manual
problem is a valid and useful failure cause), timings, dialogs you saw. Then search the whole text for
every `redact.txt` term and fix any hit. Print it; never upload it, save it into a repo or push it.

For a failure before uiagent ran (download, antivirus, sign-in), write the same template by hand with
`Failed stage: download | start | sign-in`, the command, and its full error text.

## COMMON FAILURES

| Symptom | Cause and fix |
|---|---|
| `curl: (22) … 404` | The release is being replaced (it takes a minute after a push). Wait 2 minutes, retry |
| `curl: (35)` / certificate revocation error | Corporate TLS inspection: add `--ssl-no-revoke` |
| exe deleted right after download, or "Access is denied" / "blocked by group policy" | Antivirus or AppLocker. Report it; do not try to get around it. The person may need an allow-list entry |
| download fails with "being used by another process" | An old `uiagent.exe` (MCP server, Studio, engine) still runs: `uiagent.exe engine stop`, close the others |
| first start takes 5-10 s | Normal: the one-file exe unpacks itself to `%TEMP%` |
| `no window matches` / `window not found` | Wrong title regex: run `windows`. The app may show a splash or a login dialog first: wait, then attach again |
| tree is empty or `access denied` reading the app | The app runs elevated (as administrator) and uiagent does not. Run uiagent at the same level, or report it |
| `ui_act` says ok but nothing changed | The control ignores the UIA pattern. Try `type` (posted keystrokes); with permission `ui_policy keyboard` |
| `session 'default' ended: ...` or `no session 'default'` | Its app closed, it was unused too long, or nothing was attached: `call ui_attach` again |
| `PolicyRefused` | The action needs a higher input policy than `UIAGENT_MAX_POLICY` allows on this PC |
| step times out on a slow operation | `--timeout` higher; report the time the app really needed |
| Copilot: tools from `uiagent` missing | MCP not allowed by policy, wrong path in the config, or the server failed: run `uiagent.exe --version` in the same shell |
| Copilot: not signed in / 401 | `copilot login` again (COPILOT, Sign in) |

## ENVIRONMENT

| Variable | Effect |
|---|---|
| `UIAGENT_LOG` | log file or folder; `off` disables the MCP server's log |
| `UIAGENT_LOG_NAMES_ONLY=1` | names-only mode (what the work loop uses) |
| `UIAGENT_LOG_STRICT=1` | strict mode |
| `UIAGENT_REDACT_FILE` | another redact file than `%LOCALAPPDATA%\uiagent\local\redact.txt` |
| `UIAGENT_WORKSPACE` | a folder of `apps/<app>/scripts/…` to use instead of the one in the exe |
| `UIAGENT_DESKTOP` | name of the hidden desktop of `--background` (default `uiagent`); another name keeps two users of it apart |
| `UIAGENT_PARAMS` | Parameter values as a JSON object |
| `UIAGENT_MAX_POLICY` | highest input policy allowed here (`headless`, `keyboard`, `mouse`) |
| `UIAGENT_STUDIO_DIR` | Studio's data folder (default `%LOCALAPPDATA%\uiagent\studio`); each has its own engine |
| `UIAGENT_STUDIO_PORT` | the engine's port (default 8770; a free one when it is taken) |
| `UIAGENT_MODEL_DIR` | the folder of App Models and Scripts (default `%LOCALAPPDATA%\uiagent\models`) |
| `UIAGENT_DOCS_ROOT` | the folder of the apps' documentation (default `%LOCALAPPDATA%\uiagent\docs`) |
| `UIAGENT_MAP_DIR` | the folder of the screens that `call` and MCP remember (default `%LOCALAPPDATA%\uiagent\maps`) |
| `UIAGENT_STUDIO_URL` | use only the engine at this address, never start one (as `--url`) |
| `UIAGENT_TEST_GOAL` | default for `--goal` |

## SEE ALSO

Source, design and the developer's side: https://github.com/sanu443/uiagent (`docs/release.md`,
`docs/headless.md`). The work PC never needs the source.
