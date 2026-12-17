# The release tests: `uiagent-tests.zip`

A release carries its own tests. The work PC's agent unpacks `uiagent-tests.zip` next to `uiagent.exe` and `AGENT_MANUAL.md`, runs
one command, and sends back one report; no person checks anything and no LLM judges. The same zip runs at home on the exact
staged files before they are published: `publish-release.ps1`'s gate ([release.md](release.md#the-gate)).

They drive uiagent through the interfaces the manual documents, mostly **the engine's HTTP API** (ticket 09 of
[http-api](../.scratch/http-api/spec.md)): `Invoke-WebRequest` against an engine the run starts (`engine start --background
--json`), for Studio's functions (registering an app, saving, publishing and running a Script, a Script file run) and the apps
(sessions and tool calls, the reads, the tree watch). Commands remain only where the command is the subject or there is no
route: `--version`, `engine start`, the witness `tree --watch` (a second process that waits for the app before it starts),
`windows` on the user's desktop, `background close` in the cleanup. MCP over stdio stays one test per editor. Decision: the amendment of 2026-12-16 in [.scratch/exe-blackbox-tests/spec.md](../.scratch/exe-blackbox-tests/spec.md),
ticket 12. The release loop around it: [release.md](release.md).

These are not the pytest black-box suite (tickets 04-10): that one needs Python and the repo; this one needs only Windows
PowerShell 5.1 or PowerShell 7, and shares no code with it.

## Files

| File | Owns |
|---|---|
| `release-tests/run-tests.ps1` | The runner: options, app discovery, isolation, the engine and its API (`Start-Engine`, `Api`, `Start-Operation` / `Wait-Operation`, `Start-Watch` / `Read-Watch`, `Read-App`, `Call-Tool`), the tests, the witness checks, cleanup, the report. Its header comment has the command line |
| `release-tests/GUIDE.md` | What the agent that runs it reads: the one command (and a script-block form for PCs that refuse script files), options, time, exit codes, what to send back, what never to do. Shipped in the zip |
| `build-release-tests.ps1` | Packs both into `uiagent-tests.zip` (one folder `uiagent-tests\`); default `dist\uiagent-tests.zip`, `-Out` for another place. The release script calls it (ticket 11) |
| `tests/unit/test_release_tests.py` | The zip's contents; both PowerShells parse the script (ASCII only); exit 2 without an exe; on a fake exe built with `csc.exe` (which also serves a fake engine on a free port): no testable app fails, a missing app is skipped, a wrong `-Commit` fails, the report has no user name or home path, an app to test starts the engine from the copy, registers the app with `X-Studio: 1` and stops the engine at the end. Every run starts a copy of `release-tests\` in a temp `uiagent-tests\` folder, and the module fails if the repo's `release-tests\` changed: Bitdefender's behaviour detection (ATC) once judged such a run malicious (an unsigned fake exe started from a `-ExecutionPolicy Bypass` script), deleted the script it was started from and then refused that path ("Access denied"); from a copy, only the copy is at risk |

## A run, in order (`run-tests.ps1`)

1. **Where things are.** The exe: `-Exe`, else next to `uiagent-tests\` or inside it. Results: `-Out`, else
   `uiagent-test-results\<date-time>\` next to `uiagent-tests\`: `report.md`, `report.json`, `logs\` (each command's output in
   `commands.txt`, run logs, the MCP exchange), `witness\` (the witness's lines per test), `work\` (deleted when all passed, unless
   `-Keep`).
2. **Isolation** (this process's environment, inherited by every command): a copy of the exe in `work\`, with its `_internal\`
   folder when it has one: the folder build runs only with it (so every process from that file is this run's), every `UIAGENT_*` variable of the user removed but the PC's cap `UIAGENT_MAX_POLICY`, uiagent's
   folders (`UIAGENT_STUDIO_DIR`, `_MODEL_DIR`, `_DOCS_ROOT`, `_MAP_DIR`, `_LOG`, and `LOCALAPPDATA` for sessions and background
   records) in `work\data`, port `0`, `UIAGENT_LEARN=0`, its own hidden desktop `uiagent-release-tests-<pid>`, and
   `UIAGENT_WORKSPACE` = `work\workspace`, where each app gets `app.json` and a `profile.json` whose `new_instance` starts a
   separate copy: Notepad++ with `-multiInst -nosession -settingsDir=<own folder>`, Eclipse with `-data <new workspace>
   -configuration <new folder>`. The user's environment is put back at the end.
3. **Apps** (`New-Apps`, `Find-Exe`): Notepad++, Windows Notepad, Eclipse, each from its option, else usual folders, App Paths,
   PATH, Start menu shortcuts, a shallow search. Not found: skipped. **Open on the user's desktop** (`Open-ByUser`: `uiagent.exe
   windows` without `--background`), or for Notepad any running Notepad process (it runs one process for all windows): skipped,
   never touched. `-App` picks one. No app tested at all: the test `apps` fails.
4. **The engine** (`Start-Engine`, test `engine`, once, before the first app tested): `engine start --background --json` from the copy,
   on this run's desktop, then `GET /api/engine` must say `api: 1`. One engine serves the whole run; the apps are tested one
   after the other ([Speed](#speed)). **Registering**
   (`Register-App`, test `<app>/register`): `POST /api/apps` with the app's workspace folder as its App Model folder (its
   `profile.json` is there), and "explore this app first?" answered no.
5. **Per editor** (`Test-Editor`; Notepad's flavor, Windows 11 or classic, is read from its tree by `Set-NotepadFlavor`):
   `read` (`POST /api/sessions/S/start` with `new_instance`, then `POST /api/read/tree|windows|snapshot|find|describe|menu`, the
   menu where there is a native menu bar), `call` (type and save by `POST /api/sessions/S/call/ui_act|ui_wait`, watched by
   `POST /api/read/tree/watch`, whose `done` must say `closed`), `script` (a generated Script saved by `POST /api/apps/APP/scripts`,
   published, and its published revision run as an Operator's run with `new_instance`, the witness started before the app; the run's
   `done` must be ok), `must-fail` (the same Script with a wrong check as a file, run by `POST /api/runs` `test`: code 1, the one
   failed step is the wrong check and the last step, the witness saw the real text, no file), `mcp` (`mcp --background` over
   stdio: initialize, tools/list, `ui_start`, type, `ui_snapshot`, then one `POST /api/read/tree`). Each test closes its app. A
   long operation is started with `wait: false` and read by `GET /api/operations/ID/events?after=0` once it ended.
6. **Eclipse** (`Test-Eclipse`): the manual's general-project Script in a new workspace as a file run by `POST /api/runs`
   (`test`), `POST /api/read/find` on the result, then the witness (workbench, the `New Project` window, the project in the Project Explorer with the wizard gone, in that
   order; ended `closed`) and the files (`<workspace>\<name>\.project`).
7. **The user's folders** (`Save-Guards` / `Restore-Guards`): what an app writes whatever its options say is copied before and
   put back after it ended: Notepad++'s `%APPDATA%\Notepad++` (it shouldn't change), Windows Notepad's `LocalState` (its open tabs:
   it writes them for every window, also ours) and `Settings`, Eclipse's `~\.eclipse` (Oomph's `locations.setup` gains each new
   workspace). Eclipse's `configuration\.settings` next to `eclipse.exe` is only compared (`-configuration` keeps it unchanged).
   Test `<app>/user-files`: fails if anything is still different; its note lists what was put back.
8. **Cleanup** (`Close-App`, `Stop-Engine`, `Stop-Ours`, `Find-Ours`): after each test `DELETE /api/sessions/S`, every process of
   the app with a window on this run's desktop remembered (`POST /api/read/windows`; Windows 11's Notepad starts through a stub, so
   nothing else names it), `POST /api/background/close` with `force`, its `timeout` 0 where the test leaves unsaved text (the app
   asks "Save?" and nobody answers), then what is left is ended. After the last app the
   engine is stopped, then every process of
   this run is ended: in this Windows session, started after the run began, and either known to it (started by it, or a pid
   uiagent named, remembered with its start time: a pid is reused, once by a system `svchost.exe` during a run here), or from
   the exe copy, or started by one of those after it. Windows 11 Notepad isn't in uiagent's background record (it is started through a stub); the
   sweep ends it. Test `no-leftovers` checks that nothing is left, also after a failure.
9. **Report** (`Write-Report`): `report.json` and `report.md`: result, `--version`, SHA-256 of the exe, PowerShell and Windows
   versions, apps (tested or skipped, why), every test with seconds, and for a failure what was expected, what was found, and the
   log's path relative to the results folder. Exit 0 only when no test failed; 1 otherwise; 2 when it can't start.

## The witness checks

Two observers: the engine's tree watch (`Start-Watch` / `Read-Watch`, the `call` test, where the app already runs) and a witness
process. `Start-Witness` runs `uiagent.exe tree <--pid P | --process X> --background --watch --wait W --seconds S` with its output in a file
(fields: [tree.md](tree.md) and the manual's `tree`). `Read-Witness` parses each line: dictionaries on both PowerShells
(`Parse-Json`: `ConvertFrom-Json -AsHashtable` on 7, `JavaScriptSerializer` without the 2 MB limit on 5.1). `Assert-Seen` needs
each stage (`Test-Stage`: `editor` text, `saved` title, `menubar`, `window`, `created`) in some tree, in order; never that nothing
happened between them (a state shorter than one read can be missed). The editor's text is its `name` in Notepad++ (Scintilla) and
its `value` in Notepad. `-Break` changes one expected text per app, so the run must fail: the proof that the checks can fail.

`Wait-FirstTree` and `Wait-Stage` let an observer see the first and the last state before the run goes on; they never judge. In
the `script` test an optional step for a button that doesn't exist holds the Script for 1 s, so the witness sees the editor empty.

## Speed

All three apps take 94 s on this PC (2026-12-17, folder build, Windows PowerShell 5.1, three runs: 93.6 to 95.1 s); 269 s before
that day's changes. The work PC needed 1133 s for the older release `72b7a98`: 64 starts of a one-file exe that unpacks itself each
time ([release.md](release.md#start-time)), and the waits below. What the time was, so that it doesn't come back:

| Waste | Was | Now |
|---|---|---|
| A Script run looked 10 s for the app's window before it started the app (a uiagent bug, every run of an app that wasn't open) | 10 s per start | started at once (`runs.start_or_attach`, `background.coming_up`) |
| Closing an app with unsaved text waited for its "Save?" dialog | 20 s per test | ended at once |
| Windows 11's Notepad wasn't known as this run's, so the witness waited for a close that didn't come | 20 s per test | found by its window on this run's desktop |
| The wrong check in `must-fail` was retried for a step's whole default timeout | 10 s | `timeout: 1` on that check |
| An engine per app, fixed sleeps | about 15 s | one engine; waits for a condition |

What is left is work: Eclipse's start (10 s) and reading windows through UI Automation. A Save As dialog (222 elements, mostly its
file list) takes 0.5 s to read, a step reads it about twice, and a witness reading at the same time slows the steps: it pauses 0.5 s
between two reads (Eclipse 1 s). Don't test the apps at the same time, not even each on a desktop of its own: tried on 2026-12-17,
it took 71 s instead of 99 s, but every step took two to three times as long, which on a slow PC comes near the steps' timeouts.

## Privacy of the report

`Hide-Private` replaces the results folder, `%LOCALAPPDATA%`, `%APPDATA%`, `%TEMP%`, `%USERPROFILE%` (also in `/` and JSON-escaped
form) and the user, computer and domain names. `Show-Text` shows a text read from an app only when this run typed it (the
`Known` list); anything else becomes its length, so no document text of the user can reach the report. Logs and witness files
stay on the PC (GUIDE.md says never to send them).

## Traps (Windows PowerShell 5.1)

- The script is ASCII only: 5.1 reads a file without BOM as ANSI. The unit test enforces it.
- Started from PowerShell 7, 5.1 inherits PS 7's `PSModulePath` and can't load `Get-FileHash`, `Get-CimInstance`: the runner resets
  it for its own process; hashes and the zip use .NET directly.
- A redirected stdin gets a UTF-8 BOM at once when the console's input code page is 65001. An exe before ticket 06 answers the
  first message with "parse error"; newer ones skip the BOM ([workflow.md](workflow.md#the-layers)). `Test-Mcp` still sets
  `[Console]::InputEncoding` to UTF-8 without BOM first, so older exes pass too.
- Script variables are case-insensitive: a local `$apps` overwrote `$script:Apps`. Test bodies are script blocks that see their
  caller's variables, so `Run-Test`'s parameters have names (`$tName` ...) that no body uses.
- `Start-Process -ArgumentList` with a string passes it as is: `Join-Args` quotes by the command-line rules. No `ProcessStartInfo.ArgumentList` on 5.1.
- A witness file is still open for writing: read it with `FileShare.ReadWrite` (`Read-Shared`).

## Limits

- Classic Notepad (Windows 10, or Windows 11 without the Store Notepad) is coded (`Set-NotepadFlavor`) but not run yet; this PC
  has only Windows 11's Notepad.
- Windows 11 Notepad runs all its windows in one process: a Notepad the user opens during the run joins the hidden one and is
  closed with it. GUIDE.md asks for nothing; the report shows Notepad skipped when it was open at the start.
- Restoring a guarded folder also undoes what another program wrote there during the run (at home: other agents' Eclipse runs in
  `locations.setup`, which is only a list of workspaces).
- Constrained Language Mode (AppLocker, WDAC) stops the script's .NET calls; not handled.
- Windows PowerShell's `Invoke-RestMethod` reads JSON only up to 2 MB, and a tree of Eclipse is bigger: `Api` uses
  `Invoke-WebRequest` and the script's own JSON reader (`Parse-Json`). It talks to 127.0.0.1 without a proxy (`-NoProxy` on 7, an
  empty `WebProxy` on 5.1).

## Checks

```powershell
py -3 -m pytest tests/unit/test_release_tests.py -q          # packaging, both PowerShells, exit codes, privacy (fake exe)
.\build-release-tests.ps1                                     # dist\uiagent-tests.zip; unpack it in dist\uiagent\, then:
powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1           # all apps: exit 0
powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1 -App notepad++ -Break   # must exit 1
```

Close Notepad++, Notepad and Eclipse first, or they are skipped.
