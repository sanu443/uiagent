# The release tests: `uiagent-tests.zip`

A release carries its own tests. The work PC's agent unpacks `uiagent-tests.zip` next to `uiagent.exe` and `AGENT_MANUAL.md`, runs
one command, and sends back one report; no person checks anything and no LLM judges. The same zip runs at home against the exact
exe to be published. Decision: the amendment of 2026-12-16 in [.scratch/exe-blackbox-tests/spec.md](../.scratch/exe-blackbox-tests/spec.md),
ticket 12. The release loop around it: [release.md](release.md).

These are not the pytest black-box suite (tickets 04-10): that one needs Python and the repo; this one needs only Windows
PowerShell 5.1 or PowerShell 7, and shares no code with it.

## Files

| File | Owns |
|---|---|
| `release-tests/run-tests.ps1` | The runner: options, app discovery, isolation, the tests, the witness checks, cleanup, the report. Its header comment has the command line |
| `release-tests/GUIDE.md` | What the agent that runs it reads: the one command (and a script-block form for PCs that refuse script files), options, time, exit codes, what to send back, what never to do. Shipped in the zip |
| `build-release-tests.ps1` | Packs both into `uiagent-tests.zip` (one folder `uiagent-tests\`); default `dist\uiagent-tests.zip`, `-Out` for another place. The release script calls it (ticket 11) |
| `tests/unit/test_release_tests.py` | The zip's contents; both PowerShells parse the script (ASCII only); exit 2 without an exe; on a fake exe built with `csc.exe`: no testable app fails, a missing app is skipped, a wrong `-Commit` fails, the report has no user name or home path |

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
4. **Per editor** (`Test-Editor`; Notepad's flavor, Windows 11 or classic, is read from its tree by `Set-NotepadFlavor`):
   `read` (`call ui_start` in a session, then `tree --pid`, `windows`, `snapshot`, `find`, `describe`, `menu` where there is a native
   menu bar), `call` (type and save by `call ui_act` / `ui_wait`, watched), `script` (a generated Script run by `test`, the
   witness started before the app), `must-fail` (the same Script with a wrong check: exit 1, the one failed step is the wrong check,
   no later step ran, the witness saw the real text, no file), `mcp` (`mcp --background` over stdio: initialize, tools/list,
   `ui_start`, type, `ui_snapshot`, then one `tree` read). Each test closes its app.
5. **Eclipse** (`Test-Eclipse`): the manual's general-project Script in a new workspace by `test`, `find` on the result while it
   runs, then the witness (workbench, the `New Project` window, the project in the Project Explorer with the wizard gone, in that
   order; ended `closed`) and the files (`<workspace>\<name>\.project`).
6. **The user's folders** (`Save-Guards` / `Restore-Guards`): what an app writes whatever its options say is copied before and
   put back after it ended: Notepad++'s `%APPDATA%\Notepad++` (it shouldn't change), Windows Notepad's `LocalState` (its open tabs:
   it writes them for every window, also ours) and `Settings`, Eclipse's `~\.eclipse` (Oomph's `locations.setup` gains each new
   workspace). Eclipse's `configuration\.settings` next to `eclipse.exe` is only compared (`-configuration` keeps it unchanged).
   Test `<app>/user-files`: fails if anything is still different; its note lists what was put back.
7. **Cleanup** (`Close-App`, `Stop-Ours`, `Find-Ours`): `session detach`, `background close --force`, then every process of
   this run is ended: in this Windows session, started after the run began, and either known to it (started by it, or a pid
   uiagent named, remembered with its start time: a pid is reused, once by a system `svchost.exe` during a run here), or from
   the exe copy, or started by one of those after it. Windows 11 Notepad isn't in uiagent's background record (it is started through a stub); the
   sweep ends it. Test `no-leftovers` checks that nothing is left, also after a failure.
8. **Report** (`Write-Report`): `report.json` and `report.md`: result, `--version`, SHA-256 of the exe, PowerShell and Windows
   versions, apps (tested or skipped, why), every test with seconds, and for a failure what was expected, what was found, and the
   log's path relative to the results folder. Exit 0 only when no test failed; 1 otherwise; 2 when it can't start.

## The witness checks

`Start-Witness` runs `uiagent.exe tree <--pid P | --process X> --background --watch --wait W --seconds S` with its output in a file
(fields: [tree.md](tree.md) and the manual's `tree`). `Read-Witness` parses each line: dictionaries on both PowerShells
(`Parse-Json`: `ConvertFrom-Json -AsHashtable` on 7, `JavaScriptSerializer` without the 2 MB limit on 5.1). `Assert-Seen` needs
each stage (`Test-Stage`: `editor` text, `saved` title, `menubar`, `window`, `created`) in some tree, in order; never that nothing
happened between them (a state shorter than one read can be missed). The editor's text is its `name` in Notepad++ (Scintilla) and
its `value` in Notepad. `-Break` changes one expected text per app, so the run must fail: the proof that the checks can fail.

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
- Times on this PC (2026-12-16): Notepad++ about 3 minutes, Notepad about 4, Eclipse about 1.5; measured before the release
  became a folder build, when `uiagent.exe --version` alone took about 11 s from a new copy (now under 1 s: [release.md](release.md#start-time)).

## Checks

```powershell
py -3 -m pytest tests/unit/test_release_tests.py -q          # packaging, both PowerShells, exit codes, privacy (fake exe)
.\build-release-tests.ps1                                     # dist\uiagent-tests.zip; unpack it in dist\uiagent\, then:
powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1           # all apps: exit 0
powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1 -App notepad++ -Break   # must exit 1
```

Close Notepad++, Notepad and Eclipse first, or they are skipped.
