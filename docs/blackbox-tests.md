# Black-box tests of the built exe (`tests/blackbox/`)

The suite tests `uiagent.exe` the way the work PC's agent uses it: it gets only the exe and `AGENT_MANUAL.md`, runs commands,
and judges by exit codes, output, files and what the app showed (the Witness, [tree.md](tree.md)). It never imports uiagent,
and `test_suite.py` fails if a file does. Design and decisions: [spec](../.scratch/exe-blackbox-tests/spec.md) (Testing
Decisions, "The suite"). The source suites (`tests/unit`, `tests/integration`) stay; a bug found here also gets a unit test.

## Run it

```powershell
.\build-exe.ps1                                         # the suite refuses an exe that is not built from HEAD
py -3 -m pytest tests/blackbox                          # every group, on dist\uiagent\uiagent.exe
py -3 -m pytest tests/blackbox --group reading          # one group; repeat --group or comma-separate for more
py -3 -m pytest tests/blackbox --exe D:\x\uiagent.exe   # another build (its _internal\ beside it); --keep keeps folders
```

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

## Groups

A group is one file `test_<group>.py`; `--group <group>` runs it. The groups of the spec: reading, Scripts, MCP and sessions,
Exploration and App Model, conversations (no LLM), Studio's other commands, LLM.

| File | Covers |
|---|---|
| `test_suite.py` | The suite's own promises: no import of uiagent, a Box reaches no Python and no repo, a missing or old exe, closing ends only what was started (also after a killed run), a failed test keeps its folder |
| `test_reading.py` | `windows`, `snapshot`, `find`, `describe`, `menu`, `tree` and `tree --watch` on the demo app and Notepad++: no matching window, a wrong selector, wrong usage and their exit codes |
| `test_mcp.py` | MCP and sessions: `mcp` driven by a scripted client (`Mcp`, JSON lines on its stdio, no LLM): the tools it lists are the manual's and each is called once (demo app), Notepad++ typed and read back with the Witness agreeing, a byte order mark before the first message; `call` with refs kept between commands, two sessions on Notepad++ and Eclipse at once, the input policy's caps (`UIAGENT_MAX_POLICY`, the hidden desktop) with the app unchanged, a closed app and an unknown session (exit 1), a server started from the `mcp-config` entry and `report` on its failed call |
| `test_scripts.py` | Scripts run by `test` (and `run-script --background` from an exported zip) on Notepad++ and Eclipse started anew, judged by the Witness and the files: a new tab then its text; the right workspace, the wizard, then the project (and its `.project` on disk); twice each with other Parameter values; a wrong selector and a false expected value fail at that step (exit 1, the report names it); a Script that passes but does something else is caught; an app open on another desktop is exit 2 with the flags; the user's Notepad++ settings and Eclipse workspaces unchanged. Its Scripts: `scripts/<app>/<name>/script.json` |
| `test_exploration.py` | "Explore this app first?" (exit 2 naming both flags, `--no-explore` remembered), a Survey of Notepad++ planned then started, the App Model's pages against the dialogs the Witness saw, its settings and document unchanged, `explore follow` / `cancel` from other commands, `model export` / `import` into a clean data folder, and what `chat say`, `author say` and `explore plan` say with no LLM provider. About 7 min, most of it the Survey |
| `test_users_app.py` | A job never takes the user's own app (ticket 18): a stand-in "user" Notepad++ with its own settings, started by the test on the user's desktop (by pid; the real user's copy may be open too and is never touched); a Survey asks first with the engine on the user's desktop (`--use-open`) and on the hidden one (`--new-instance`), asks for a playground or `--real` when nothing says how to start the app with settings of its own, then runs in its own copy on the hidden desktop; the stand-in's title and settings unchanged. About 2 min |

Each group has a test that must fail (in `test_reading.py`: `test_the_witness_can_say_no`; in `test_mcp.py`:
`test_the_client_can_say_no`; in `test_scripts.py`: `test_a_script_that_passes_but_does_something_else_is_caught`; in
`test_exploration.py`: `test_the_app_model_check_can_say_no`; in `test_users_app.py`: `test_the_stand_in_check_can_say_no`), so that a check that can't fail is noticed.

## The Box: one test's world (`box.py`)

Ask for the `box` fixture. Each test gets a new folder under `%TEMP%\uiagent-bb\<run>\<test>` (`--runs-root`) with:

- a copy of the exe with its `_internal\` folder (when the build has one) and the manual, and an environment (`Box.env`) with PATH = System32 and Windows PowerShell only (no
  `py`, no Python variables), its own `LOCALAPPDATA` (sessions, background records), data, log, map and workspace folders
  (`UIAGENT_*`), `UIAGENT_STUDIO_PORT=0` and a hidden desktop of its own (`Box.desktop`). The working folder is the Box.
- `box.run(*args, ok=0)`: the exe, waited for, exit code asserted (`ok=None`: any); a `Result` with `code`, `out`, `err`,
  `json()`. Every command, its exit code and time go to `commands.log`. `box.popen(...)`: one that keeps running.
- App starters, each on the Box's hidden desktop through `call ui_attach --launch --new-instance` (`Box.launch`), returning an
  `App` (`window` regex, `process`, `pid`): `box.demo()` (the WinForms app `tests/fixtures/demo_app.ps1`, copied in; its process
  is `powershell.exe`), `box.notepad_pp()` (`-multiInst -nosession` and a settings folder of its own: never the user's session),
  `box.eclipse()` (a new workspace in the Box; it opens on the Welcome page). `box.notepad_pp_app()` only registers Notepad++ in
  the Box's workspace with that `profile.json`, for `test ... --start --new-instance`; `box.eclipse_app()` does the same for
  Eclipse with a new workspace (returned; its folder name starts the workbench's title) and a `-configuration` folder of
  its own. `box.add_script(app, name, script)` puts a Script (a dict, or a `script.json` such as those in
  `tests/blackbox/scripts/`) into the Box's workspace for `test <app>/<name>`.
- **The Witness**: `with box.witness("--window", app.window, "--background") as w:` runs `tree --watch` in its own process.
  `w.until(check)` waits for a tree line where `check(line)` holds and returns its index, so the order of states can be
  asserted (`first < enabled < added`); `w.lines`, `w.trees()`, `w.ended()` (the end line, when the app closed).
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

## Cleaning up, and a failed test

- Every process the Box starts is recorded by pid **and** creation time (`procs.py`), so a reused pid is never ended. At the
  end `Box.close` runs `background close --force`, detaches the `call` sessions, stops the engine if one was started, then ends
  the recorded processes and their children. It ends nothing by name. A Box that does not close cleanly fails the test.
- A run that is killed can't clean up: its Boxes keep a `running.json`. The next run's start (`sweep`) closes the Boxes of
  runs whose pytest no longer runs, and leaves running ones (other agents' runs) alone. Ctrl+C runs the teardown as usual.
- A passed test's folder is removed. A failed one is kept and printed (`kept: <folder>` under the failure and at the end of
  the run): `commands.log`, the run logs (`logs/`), the Witness's trees (`trees/*.jsonl`, written line by line), the data.

## Add a test

1. Put it in the group's file, or start a group with a new `test_<group>.py` (and add it to the table above and to the test
   map in [AGENTS.md](../AGENTS.md)).
2. Start from what [AGENT_MANUAL.md](../AGENT_MANUAL.md) promises and check what the app showed or what is on disk, never
   uiagent's internals or an LLM's wording.
3. Take `box`, start the app with a starter, drive it with `box.run(...)`, watch it with `box.witness(...)`. Need files of your
   own? Put them in `box.dir`. Need another app? Add a starter to `Box` next to the others (`launch` does the work).
4. Don't import uiagent, don't end processes yourself (record them with `box.own(pid)`), and add a test that must fail
   when you start a group.
   A test that lets the engine start an app (Exploration, `operator run`) runs it on the hidden desktop (`engine start
   --background`, or the command's `--background`): an engine that a command starts by itself runs on the user's desktop,
   where a job asks before it goes into an app open there ([background.md](background.md#jobs-never-take-the-users-app)).
   For an Exploration give the app a playground Project or a `new_instance` command line in its `profile.json` with a
   settings folder of its own (`test_exploration.py`, `test_users_app.py` show the setup).
5. Run the group, then `py -3 -m pytest tests/unit/test_docs.py -q`.
