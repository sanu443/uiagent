# Black-box tests of the built exe (`tests/blackbox/`)

The suite tests the build the way the work PC's agent uses it: it gets only the exe and `AGENT_MANUAL.md`, drives Studio's
functions and the target apps through the engine's HTTP API ([api.md](api.md)) of an engine started once per test from that
build, and judges by HTTP statuses and JSON, files and what the app showed (the Witness: the engine's tree watch,
[tree.md](tree.md)). The command line is started only to test the command line: the groups `cli`, `mcp` and `suite`
(`CLI_GROUPS` in `box.py`, enforced for every test, [below](#the-command-line-only-to-test-the-command-line)). It never imports uiagent,
and `test_suite.py` fails if a file does. Design and decisions: [spec](../.scratch/exe-blackbox-tests/spec.md) (Testing
Decisions, "The suite"). The source suites (`tests/unit`, `tests/integration`) stay; a bug found here also gets a unit test.

## Run it

```powershell
.\build-exe.ps1                                         # the suite refuses an exe that is not built from HEAD
py -3 -m pytest tests/blackbox                          # every group, on dist\uiagent\uiagent.exe
py -3 -m pytest tests/blackbox --group reading          # one group; repeat --group or comma-separate for more
py -3 -m pytest tests/blackbox --exe D:\x\uiagent.exe   # another build (its _internal\ beside it); --keep keeps folders
py -3 -m pytest tests/blackbox --group llm --llm-fake   # the LLM group on a fake user and provider: no LLM
py -3 -m pytest tests/blackbox --group llm --llm        # the tests that call an LLM: only when asked (they cost the plan)
py -3 -m pytest tests/blackbox --report suite.json      # also a JSON report (what the release gate reads)
```

- **The report** (`--report FILE`, `conftest.py` `pytest_sessionfinish`): `{exe, version, exit, tests: [{test, group, outcome:
  passed|failed|skipped, reason, seconds, llm}], passed, failed, skipped, llm: {mode, tries}}`. `version` is the build's
  `--version` line; `llm.mode` is `real` (`--llm`) or `fake` (`--llm-fake`) when a test of the LLM group ran, else `not run`;
  `tries` are the LLM group's tries with their real calls. `publish-release.ps1` runs the suite with it on the staged build and
  `release-gate.ps1` decides from it ([release.md](release.md#the-gate)). `test_suite.py` checks it.

- **Which build:** `--exe` names the build's `uiagent.exe` (default `dist\uiagent\uiagent.exe`, the folder build of
  [release.md](release.md#the-build)). `exe_problem(exe, head)` in `box.py` is the one check, before any test: None, or the reason
  with what to do. A missing file, a `--version` line that is not an exe's (`uiagent <hash> ... (exe ...)`; a source run's
  `(source)` is refused), or one naming another commit than `head` (`git rev-parse HEAD`) stops the run with exit 1. A build with
  local changes passes if its commit is HEAD. It does not look for `_internal\`: an exe that lacks it fails its `--version`.
- Plain `pytest` (no path) does not collect this folder (`testpaths` in `pyproject.toml`): name it.
- A missing Notepad++ or Eclipse skips its tests and says where it looked (`UIAGENT_NOTEPADPP`, `UIAGENT_ECLIPSE`).
- Each test takes 10 to 40 s, mostly starting apps (~10 s each); an exe start takes ~0.3 s (~0.7 s the first in a Box, whose
  copy is new to antivirus).
- The apps run on hidden desktops, so the PC stays usable. Other copies of Notepad++ or Eclipse may be open: the suite
  uses its own, and never closes one it did not start.

## In parallel

```powershell
py -3 tests/parallel.py -n 4 tests/blackbox --llm-fake --report suite.json     # 8 minutes instead of 27
py -3 tests/parallel.py -n 10 tests/unit -q                                    # 1 minute instead of 6 to 7
```

`tests/parallel.py` runs any pytest arguments in `-n` processes without a pytest plugin package. Each test is claimed by one
worker, the slowest first (times of the last run in `%LOCALAPPDATA%\uiagent-tests\times.json`); the workers' `--report` files
become one. It passes only when every worker ended well and every collected test has an outcome (`tests/unit/test_parallel.py`).

- Tests that share something say so: `pytest.mark.together("name")` keeps the tests of one name in one process, in file order.
- A Box is already alone (own desktop, data, port), so most tests need nothing. A test that looks at *every* copy of an app on
  the PC must allow for other Boxes' copies (`test_users_app.py`).
- More processes are not faster for the black-box suite: UI Automation reads of different apps hold each other up (one read of
  Notepad++ 0.13 s alone, 1.0 s beside three others). 4 took 461 s, 6 took 402 s with two failures from the load (a Survey's read
  timed out). A single group is quickest with plain pytest.

**An app kept open between runs.** Starting Eclipse costs 10 s or more, so a Script's second run works in the Eclipse the first
one left open (`test_scripts.py`, and `runs_twice(same_app=True)` in the LLM group on fakes). That holds only because the Script
leaves the UI as the next run needs it; the test checks it: the same windows, no dialog, the same tabs and the same process
after both runs (`checks.settled`, `checks.eclipse_state`). Notepad++ starts in 1 to 3 s and is started anew.

## Groups

A group is one file `test_<group>.py`; `--group <group>` runs it. Everything is tested through routes (`box.api`); a command
is used only where the command itself is tested: the `cli` group (exit codes, `--json`, the reading commands' exit codes,
"explore this app first?" as exit 2, the Author client), `mcp` (`mcp` over stdio, `call`, `session`) and `suite`.

| File | Covers |
|---|---|
| `test_suite.py` | The suite's own promises: no import of uiagent, a Box reaches no Python and no repo, a missing or old exe, closing ends only what was started (also after a killed run, and the engine with its sessions), a failed test keeps its folder, a test outside the command-line groups that starts the exe for a command fails |
| `test_reading.py` | The read routes (`POST /api/read/WHAT`: `windows`, `snapshot`, `find`, `describe`, `menu`, `tree`) and the tree watch (the Witness) on the demo app and Notepad++: the answers the commands print with `--json`, no matching window, a wrong selector, nothing to describe (`ok: false` with the error) |
| `test_mcp.py` | MCP and sessions: `mcp` driven by a scripted client (`Mcp`, JSON lines on its stdio, no LLM): the tools it lists are the manual's and each is called once (demo app), Notepad++ typed and read back with the Witness agreeing, a byte order mark before the first message; `call` with refs kept between commands, two sessions on Notepad++ and Eclipse at once, the input policy's caps (`UIAGENT_MAX_POLICY`, the hidden desktop) with the app unchanged, a closed app and an unknown session (exit 1), a server started from the `mcp-config` entry and `report` on its failed call |
| `test_scripts.py` | Scripts run by the engine as `test` (and an exported zip, made through the API, as `run-script`), both `POST /api/runs`, on Notepad++ started anew and on one Eclipse (the second run in the open one, which the first must leave as it was: [In parallel](#in-parallel)), judged by the Witness and the files: a new tab then its text; the right workspace, the wizard, then the project (and its `.project` on disk); twice each with other Parameter values; a text only the app knows is clickable (the demo's start page), and a caption that fails; a wrong selector and a false expected value fail at that step (`code` 1; the report, and `POST /api/report` on the log, name it); a Script that passes but does something else is caught; an app open on another desktop is the 409 `already_open` (a second engine there; `GET /api/background` of it empty); the user's Notepad++ settings and Eclipse workspaces unchanged. Its Scripts: `scripts/<app>/<name>/script.json` |
| `test_exploration.py` | "Explore this app first?" (the standing question in `.../explore-first`, a session's `ui_start` refused until it is answered, the answer remembered), a Survey of Notepad++ planned then started through the jobs routes, the App Model's pages against the dialogs the Witness saw, its settings and document unchanged, a job's events picked up again by its id and the job cancelled, App Model export / import into a clean data folder (a second engine), and what a chat turn and a plan say with no LLM provider. About 7 min, most of it the Survey |
| `test_studio.py` | Studio's records through the API: apps and Projects added, shown, changed and forgotten (the App Model stays on disk), a plan shown and dropped, the Eclipse sample; a program found by name; settings changed, a wrong key or value a 400 that changes nothing; the engine stopping only after `in_use` while a turn of the fake `claude` works; the providers' state with the fake `claude` (only `auth status` called) and no Copilot |
| `test_chats.py` | Conversations by id with no LLM: created, listed, renamed, deleted; each wrong chat, app or provider a 404 naming it; a turn of the fake `claude` answered, its events picked up again by the chat's id, a second message a 400 while it answers, cancelled, reset |
| `test_authoring.py` | Making Scripts through the API: a step-list Script saved, revised, compared, rolled back, Test run on Notepad++ (Witness) and published; a failed Test run (its `repair` event), repaired in a chat of the fake `claude`, refused for publishing until a run passes; typed Parameters by preview (each wrong value named), Parameter files of both scopes, the default, a run refused for a wrong value; Python Scripts saved, run, failing, and a file run as `run-py` (`POST /api/runs`) |
| `test_operator.py` | Published Scripts through the API: the published revision runs, not a newer draft (Witness), the run history and one run's steps, export and import into a clean data folder (a second engine; `needs_app` answered by `app_path`; the Author's Parameter file only); a Script never published is a 404 and runs nothing |
| `test_sessions.py` | Sessions and reads through the API on the demo app: two sessions on two windows at once, each with its own app and refs; a tool that failed (200, `ok: false`), an unknown tool or session (404); a call past its `timeout` (504) and that session killed in the middle of it while the other answers, its app left open; a registered app started in a session; reads that name the app through one warm read session, no password in an answer; the tree watch as a long operation that sees a change, is cancelled and is picked up from a point |
| `test_coverage.py` | Every route in the manual's API REFERENCE has a black-box test: the routes read from the manual, the calls from the group files' source (`api.get/post/delete(path)`, `.call` / `.stream`, the run helpers of `api.py`); the few in `NEVER` say why (a window on the user's desktop, signing in or out, a download). Reads files only |
| `test_cli.py` | The command line's contract on a few commands against the Box's engine (`--url`): `--json`, what a command did shows in the API, a question is exit 2 naming its flag (also "explore this app first?" by `chat new`, `author new`, `call ui_start`), a failure and a group's wrong usage exit 1, a single command's wrong usage exit 2, a reading command with no matching window exit 1, the Author client without a provider, `engine start` finding the engine that runs |
| `test_llm.py` | From a wish in plain words to a Script that runs without an LLM, through the API, no person involved ([below](#the-llm-group)): fixed messages in two chats used in turn (each keeps its own history; one makes a Notepad++ Script), and an LLM with only the build, the manual and a goal playing the user from its shell through the API, for Notepad++ and for Eclipse; each published Script then run twice from a fresh start, judged by the Witness and the files. Only with `--llm` or `--llm-fake` |
| `test_example.py` | The manual's worked example "NOTEPAD++ OVER HTTP" run as printed in Windows PowerShell 5.1 (its blocks taken from the Box's `AGENT_MANUAL.md`, with the Box's Notepad++ and a work folder): register, own-settings profile, session, a Script saved, Test run, published run, files checked; then the same again in the same Box beside a stand-in "user" Notepad++ on the user's desktop (answered `already_open`, a new revision, the stand-in left alone); "A CHAT OVER HTTP" with a fake `claude` that answers the example's Script, then steps 6 to 8; and a must-fail copy with a misnamed button that stops at its first check. About 4 min |
| `test_users_app.py` | A job never takes the user's own app (ticket 18): a stand-in "user" Notepad++ with its own settings, started by the test on the user's desktop (by pid; the real user's copy may be open too and is never touched); a Survey's start (the jobs routes) asks first with an engine on the user's desktop (409 `already_open`, `use_open`) and with the Box's on the hidden one (`new_instance`), asks for a playground or `confirm_real` (`no_playground`) when nothing says how to start the app with settings of its own, then runs in its own copy on the hidden desktop; the stand-in's title and settings unchanged. About 2 min |

Each group has a test that must fail (in `test_reading.py`: `test_the_witness_can_say_no`; in `test_mcp.py`:
`test_the_client_can_say_no`; in `test_scripts.py`: `test_a_script_that_passes_but_does_something_else_is_caught`; in
`test_exploration.py`: `test_the_app_model_check_can_say_no`; in `test_users_app.py`: `test_the_stand_in_check_can_say_no`;
in `test_studio.py`: `test_settings_are_changed_and_a_wrong_one_changes_nothing`; in `test_chats.py`:
`test_the_errors_name_what_is_wrong`; in `test_authoring.py`:
`test_a_failed_run_is_repaired_in_a_chat_and_published_only_after_a_run_passes`; in `test_operator.py`:
`test_a_script_that_is_not_published_does_not_run`; in `test_cli.py`: `test_a_failure_and_wrong_usage_are_exit_1_with_the_error`;
in `test_sessions.py`: `test_a_wait_that_does_not_hold_says_so`; in `test_coverage.py`: `test_a_route_without_a_test_is_found`;
in `test_llm.py`: `test_the_judges_can_say_no`; in `test_example.py`: `test_the_example_stops_at_the_first_surprise`; in `test_suite.py`: `test_a_missing_or_old_exe_says_what_to_do` and
`test_a_test_that_starts_the_exe_for_a_command_fails`), so that a check that can't fail is noticed.

## Times (http-api ticket 05, 2026-12-16, this PC, one process)

Minutes per group (setup + call + teardown, from `--durations=0`). Before: the one-file exe, every Studio function through a
command (the groups of `exe-blackbox-tests-09` for the ported ones). After: the folder build (ticket 04) and Studio through
`box.api`. The reading group changed nothing but the build, so its drop is the build's share; the ported groups' drop is
mostly the API (one command start per step before, a few ms per request now).

| Group | Before | After |
|---|---|---|
| reading | 8.6 | 2.8 |
| scripts | 8.2 | 5.5 |
| mcp | 7.3 | 3.0 |
| exploration | 7.7 | 2.8 |
| users_app | 1.6 | 0.6 |
| suite | 1.2 | 0.6 |
| studio | 3.9 | 0.3 |
| chats | 2.6 | 0.3 |
| authoring (before: also the Author client, 2.2) | 7.9 | 2.1 |
| operator | 2.6 | 0.7 |
| cli | — | 0.2 |
| **Whole suite** | 34.7 + 17.0 | 19.1 (67 tests) |

### Ticket 11: the command line only to test the command line (2026-12-16, this PC)

Before: ticket 05's "After" above (the latest measured whole run, 67 tests). After: every group through the API, the
Witness as the engine's tree watch, cleanup through `/api/background`; 110 tests (the groups `sessions`, `coverage` and
more tests came with tickets 06-10, so the whole suite is not the same set). The LLM group was not run (`--llm` not given).

| Group | Before | After |
|---|---|---|
| reading | 2.8 | 1.7 |
| scripts | 5.5 | 4.8 |
| mcp | 3.0 | 2.7 |
| exploration | 2.8 | 1.9 |
| users_app | 0.6 | 0.6 |
| suite | 0.6 | 0.6 |
| studio | 0.3 | 0.4 |
| chats | 0.3 | 0.3 |
| authoring | 2.1 | 1.9 |
| operator | 0.7 | 0.7 |
| cli (now also the reading commands' exit codes) | 0.2 | 0.8 |
| sessions | — | 0.9 |
| **Whole suite** | 19.1 (67 tests) | 17.5 (110 tests) |

## The Box: one test's world (`box.py`)

Ask for the `box` fixture. Each test gets a new folder under `%TEMP%\uiagent-bb\<run>\<test>` (`--runs-root`) with:

- a copy of the exe with its `_internal\` folder (when the build has one) and the manual, and an environment (`Box.env`) with PATH = System32 and Windows PowerShell only (no
  `py`, no Python variables), its own `LOCALAPPDATA` (sessions, background records), data, log, map and workspace folders
  (`UIAGENT_*`), `UIAGENT_STUDIO_PORT=0` and a hidden desktop of its own (`Box.desktop`). The working folder is the Box.
- `box.api` (`api.py`, standard library only): the engine of the Box's data folder, started at the first use by
  `engine start --background` (`studio --auto` from the Box's copy of the build, on its hidden desktop, port 0; the one start
  of the exe a test outside the command-line groups makes) and ended at `close`; `box.engine(env=...)` starts another for
  another data folder (a clean one, for an import) and returns its `Api`; `box.engine(background=False)` one on the user's
  desktop. `api.events(method, path)` yields a stream's events as they come.
  `api.get / post / delete(path, ok=200, query=...)` return the JSON (an error's body too) and assert the status; `data=bytes`
  sends a zip, `raw=True` returns bytes; `api.stream(method, path)` returns an event stream's events. **Script runs go through
  `api.run_script(app, sid, **body)`, `run_python(app, path, params)` and `run_file(command, target, **body)` only**: each
  starts the run as a long operation (`wait: false`), reads its events from `/api/operations/<id>/events` and returns a `Run`
  (`events`, `done`, `of(type)`, `operation`, or `body` when it did not run), so a change of how runs start stays in one place.
  Every request goes to `commands.log` with its status and time.
- `box.add_app(name, exe, **fields)` registers an app through the API; `box.register_notepad_pp()` registers Notepad++ with an
  App Model folder whose `profile.json` starts it with settings of its own, and a playground Project, for runs the engine starts;
  `box.fake_claude(answer)` puts a fake `claude` CLI (`fakes/claude.cs`, built with .NET Framework's `csc.exe`, no LLM) first on
  the Box's PATH, before the engine starts: it answers with `answer.txt`, waits `delay.txt` seconds if there, logs to
  `calls.txt` and `inbox.txt`.
- **The build** is put into the Box by `copy_build` (and `EXE`) in `box.py`, the one place that knows its shape.
- `box.run(*args, ok=0)`: the exe, waited for, exit code asserted (`ok=None`: any); a `Result` with `code`, `out`, `err`,
  `json()`. Every command, its exit code and time go to `commands.log`. `box.popen(...)`: one that keeps running. Only for
  the command-line groups (below). `box.background()`: `GET /api/background`, the apps uiagent started on the Box's desktop.
- App starters, each on the Box's hidden desktop through a session's `ui_attach` with `launch` and `new_instance`
  (`POST /api/sessions/NAME/attach`, then the session closed: `Box.launch`), returning an
  `App` (`window` regex, `process`, `pid`): `box.demo()` (the WinForms app `tests/fixtures/demo_app.ps1`, copied in; its process
  is `powershell.exe`), `box.notepad_pp()` (`-multiInst -nosession` and a settings folder of its own: never the user's session),
  `box.eclipse()` (a new workspace in the Box; it opens on the Welcome page). `box.notepad_pp_app()` only registers Notepad++ in
  the Box's workspace with that `profile.json`, for `test ... --start --new-instance`; `box.eclipse_app()` does the same for
  Eclipse with a new workspace (returned; its folder name starts the workbench's title) and a `-configuration` folder of
  its own. `box.add_script(app, name, script)` puts a Script (a dict, or a `script.json` such as those in
  `tests/blackbox/scripts/`) into the Box's workspace for `test <app>/<name>`.
- **The Witness**: `with box.witness(window=app.window) as w:` (or `process=`, `pid=`; `wait=` seconds for the window,
  `seconds=`) is the engine's tree watch on the Box's hidden desktop (`POST /api/read/tree/watch`, a long operation read
  live from `/api/operations/<id>/events` on a thread; cancelled on exit), so it costs no process of its own.
  `w.until(check)` waits for a tree event where `check(line)` holds and returns its index, so the order of states can be
  asserted (`first < enabled < added`); `w.lines`, `w.trees()`, `w.ended()` (the `done` event, when the app closed).
  `walk` and `find(line, role=, name=, id=)` search a whole line. Assert only states that last, never that nothing happened
  between two of them. `w.until(check, after=i)` looks only at lines after line `i`.

## Witness checks: judging a Script run (`checks.py`)

What the Witness must have seen when a Script ran, per app, for any Script (this group's, and an LLM's in the LLM group):

- `in_order(w, [(say, check), ...])`: each state in a later tree line than the one before; a failure names the first state
  never seen, the ones seen, and the last tree's windows.
- Notepad++: `npp_new_tab_with_text(w, text)` (a new tab shown while its editor doesn't hold the text yet, then the text in
  that tab: the window `*new 2 - Notepad++`), with `npp_tabs`, `npp_texts` (a Scintilla pane's name is its text), `npp_window`.
- Eclipse: `eclipse_new_project(w, workspace, name)` (the workbench whose title starts with the workspace folder's name, the
  window `New Project` anywhere in the tree, then the project as a tree item with the wizard gone) and
  `eclipse_project_on_disk(workspace, name)` (its `.project`).
- `user_files()`: a fingerprint of the user's Notepad++ `config.xml` / `session.xml` and of every file outside `.metadata` in
  `~/eclipse-w*` workspaces (plus their registered projects). Equal before and after (`test_scripts.py`'s fixture
  `untouched`). It can't see Eclipse's `.metadata`, which an Eclipse the user has open writes to.

A state shorter than one read plus the interval can be missed (Notepad++ ~0.3 s, Eclipse ~1.5 s): choose states that last
until the next one, as `npp_new_tab_with_text` does (the tab without the full text lasts while the text is typed).

## The LLM group

`test_llm.py`, its tools in `llm.py`, its fakes in `fakes/` (`fake_claude.py`, `fake_user.py`). The three tests marked
`llm` are deselected unless the run says `--llm` (real Claude on both sides; `--llm-model`, default sonnet) or
`--llm-fake`; a plain run of the suite or of `--group llm` runs only the tests that need no LLM:
`test_the_judges_can_say_no` and the transcript judge's own cases (reading outside the Box must fail, inside must not).
Decisions: the spec's Testing Decisions and http-api ticket 08's comments.

- **Two sides.** The user's side (`play_user`) is `claude -p` started in the Box with `USER_PROMPT` (the goal, what is
  set up, the rules): only the tools `PowerShell`, `Read` and `Glob`, no MCP, and reading only in its Box
  (`read_rules`: `Read(//c/...Box/**)` in the short and the long form of the path, which also bounds `Glob`). It drives the engine's HTTP API from its
  shell as the manual's examples do: `api.ps1` in the Box is the manual's helper `api` (THE CONTRACT), cut out of the
  Box's `AGENT_MANUAL.md` by `api_ps1` with `$e` set to the Box's engine.json, and every command dot-sources it (the
  tool keeps no shell state). Its stream-json transcript is `user.transcript.jsonl`. Studio's provider is the engine's
  own `claude`. Copilot is not used at home.
- **Setup through the API, no LLM** (`prepare`, `npp_studio`, `eclipse_studio`): the provider and model in the settings,
  the sign-in read from `GET /api/providers/claude/status` (skips when signed out; never signs in), the app registered
  with a `profile.json` whose `new_instance` starts it on data of the Box (Notepad++ settings folder, a new Eclipse
  workspace and configuration folder), that folder or workspace the playground Project, "explore first?" answered no.
- **Tries** (fixture `tries` in `conftest.py`): each try gets a new Box and a time limit (`deadline`); a failed try's
  folder is kept (transcripts, run logs, chats, trees), and the test passes if either try passes. The summary section
  "LLM tries" names each try, PASSED or FAILED, the reason, and its real LLM calls: the user's side started, and the
  provider turns, counted as the user messages stored in the Box's chats before it closes (`messages_sent`).
- **Judges, never an LLM**: `user_problems` (the transcript: only those tools; nothing read, globbed or listed outside
  the Box, by `Read`, `Glob` or PowerShell's reading and listing cmdlets, `cd` and `[IO.File]::` (`outside_the_box`;
  `$env:` and `~` count as outside; other variables are not followed); no command that writes a file, starts or
  stops a program, the exe included, or sends a Script; at least two messages through `POST /api/apps/APP/chat`),
  `made_by_chats` (every revision has `source` `agent` and a chat), `tried_before_draft` (an acting MCP tool that
  worked in the run log before the first draft's time), `history` (each chat holds only its own messages), and
  `runs_twice` (the Box's apps closed, then the published revision run by `POST .../run` with another value and
  `new_instance`, the Witness and `checks.py` deciding).
- **The fakes** (`--llm-fake`, and the must-fail test): `fake_claude.py`, built into `claude.exe` by `fake_exe` (pip's
  script launcher: arguments arrive unchanged, which a `.cmd` would not do), speaks the provider's stream-json, starts
  the MCP server from `--mcp-config`, fires one menu entry and answers with the group's own Scripts as drafts;
  `fake_user.py` runs a fixed list of PowerShell commands through `api.ps1` (`plays`, or `cheats`: lists the folder above its Box, writes the Script
  itself and sends it with `POST /api/apps/APP/scripts`).
- Times and what real runs found: ticket 08's comments.

## The command line only to test the command line

`cli_starts_problem` in `box.py`, applied by the `box` fixture to every test after it ran: a test in a file outside
`CLI_GROUPS` (`test_cli.py`, `test_mcp.py`, `test_suite.py`, each with its reason) may start the exe only for its Box's engine
(`BOOTSTRAP`, or `USER_BOOTSTRAP` for one on the user's desktop); any other start (`Box.starts`, every `run` and `popen`)
fails the test, naming the commands. `CLI_EXCEPTIONS` would hold a test that may anyway, with why (empty). The engine's own
children (a Script file run, sessions) are not the test's starts. `test_suite.py` checks the rule, and that it fails (a
self-check test seen as one of `test_reading.py`, `BB_AS_FILE`). The LLM group's tries make their own Boxes and are not
checked.

## Cleaning up, and a failed test

- Every process the Box starts is recorded by pid **and** creation time (`procs.py`), so a reused pid is never ended. At the
  end `Box.close`, through the API of the engine that runs for the Box's data folder, closes the apps uiagent started on the
  hidden desktop (`POST /api/background/close` with `force`), closes the running sessions and stops the engine; a Box whose
  engine never ran (a command-line test) does the same by commands. Then it ends the recorded processes and their children.
  It ends nothing by name. A Box that does not close cleanly fails the test.
- A run that is killed can't clean up: its Boxes keep a `running.json`. The next run's start (`sweep`) closes the Boxes of
  runs whose pytest no longer runs, and leaves running ones (other agents' runs) alone. Ctrl+C runs the teardown as usual.
- A passed test's folder is removed. A failed one is kept and printed (`kept: <folder>` under the failure and at the end of
  the run): `commands.log`, the run logs (`logs/`), the Witness's trees (`trees/*.jsonl`, written line by line), the data.

## Add a test

1. Put it in the group's file, or start a group with a new `test_<group>.py` (and add it to the table above and to the test
   map in [AGENTS.md](../AGENTS.md)).
2. Start from what [AGENT_MANUAL.md](../AGENT_MANUAL.md) promises and check what the app showed or what is on disk, never
   uiagent's internals or an LLM's wording.
3. Take `box`, start the app with a starter, drive Studio and the app with `box.api` (a run with `box.api.run_script` and its
   siblings, a session's tools with `/api/sessions/...`, reads with `/api/read/...`), watch it with `box.witness(...)`.
   `box.run(...)` only in a command-line group. Need files of your
   own? Put them in `box.dir`. Need another app? Add a starter to `Box` next to the others (`launch` does the work).
4. Don't import uiagent, don't end processes yourself (record them with `box.own(pid)`), and add a test that must fail
   when you start a group.
   A test that lets the engine start an app (Exploration, `operator run`) runs it on the hidden desktop (`engine start
   --background`, or the command's `--background`): an engine that a command starts by itself runs on the user's desktop,
   where a job asks before it goes into an app open there ([background.md](background.md#jobs-never-take-the-users-app)).
   For an Exploration give the app a playground Project or a `new_instance` command line in its `profile.json` with a
   settings folder of its own (`test_exploration.py`, `test_users_app.py` show the setup).
5. A new route in the manual's API REFERENCE needs a test that calls it through `box.api` (`test_coverage.py` fails until
   one does; its path as a string, an f-string or a local name holding one).
6. Run the group, then `py -3 -m pytest tests/unit/test_docs.py -q`.
