# uiagent release tests: guide for the agent that runs them

You test the `uiagent.exe` of a release on this PC and send back one report. The script decides pass or fail; you only start it,
wait, and send its report. Nothing here needs Python, git, admin rights, a sign-in or a changed execution policy.

## The one command

From the folder that holds `uiagent.exe` (with its `_internal\` folder, unpacked from `uiagent.zip`), `AGENT_MANUAL.md` and the unpacked `uiagent-tests\` folder (download: AGENT_MANUAL.md,
section RELEASE TESTS):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\uiagent-tests\run-tests.ps1
```

`-ExecutionPolicy Bypass` applies to this one process only; it changes no setting. If a company policy still refuses to run the
file ("running scripts is disabled", or "cannot be loaded"), run the same file as a script block instead:

```powershell
powershell -NoProfile -Command "& ([scriptblock]::Create((Get-Content -Raw .\uiagent-tests\run-tests.ps1))) -Exe .\uiagent.exe"
```

`pwsh` (PowerShell 7) works the same as `powershell` (Windows PowerShell 5.1).

## Options (only when your task says so)

| Option | Meaning |
|---|---|
| `-App notepad++`, `notepad`, `eclipse` | test only that app (default `all`) |
| `-NotepadPlusPlus PATH`, `-Notepad PATH`, `-Eclipse PATH` | the program's exe, when the script doesn't find it (it looks in the usual folders, App Paths, PATH and the Start menu) |
| `-Exe PATH` | the exe to test (default: `uiagent.exe` next to `uiagent-tests\`) |
| `-Commit HASH` | fail unless `uiagent.exe --version` names this commit |
| `-Out DIR` | where the results go (default: `uiagent-test-results\<date-time>\` next to `uiagent-tests\`) |
| `-Keep` | keep the work folder (app settings, workspace) also when everything passed |

## How long

About 1.5 minutes per editor (Notepad++, Notepad) and 1 minute for Eclipse: about 5 minutes for all three (measured at home,
2026-12-16); up to 30 on a slow PC. Give the command a timeout of at least 40 minutes, or start it in the background and wait for `report.md`. It prints one
line per test while it runs.

## Exit codes

| Exit | Means |
|---|---|
| 0 | every test of every app found passed (at least one app was tested) |
| 1 | a test failed, or no app could be tested (all missing or open) |
| 2 | it could not start: no `uiagent.exe`, or a wrong option |

A missing app is listed as skipped, never as passed. An app the user has open is skipped too: the tests never touch it.

## What to send back

The whole `report.md` from the results folder (the last line printed names it), and the exit code. Nothing else: the `logs\`,
`witness\` and `work\` folders stay on this PC; they may hold its paths and are only for a developer sitting at it. The report
holds no user name, home path or document text: it was written for sending.

If a test failed, add one sentence of what you saw on this PC that the report can't know (for example "Eclipse was updated
today"), and nothing else.

## Never

- Never change, shorten or "fix" `run-tests.ps1`, and never run it with `-Break` (that option makes it fail on purpose).
- Never close or stop a program the user has open to get it tested, and never stop a process by its name. The script ends
  everything it started by itself, also after a failure.
- Never run it a second time to turn a failure into a pass. Send the first report; a second run only on a new instruction, and
  then send both.
- Never send logs, the witness files or the work folder.
- Never judge the result yourself: the exit code and `report.md` are the result.

## What it does (for your report, if asked)

For each of Notepad++, Windows Notepad and Eclipse found on this PC, on a hidden desktop that is never on screen, with uiagent's
data, logs and the apps' own settings in the results folder: it starts uiagent's engine and drives it through its HTTP API, as
AGENT_MANUAL.md describes. It registers the app, starts a separate copy of it in a session, reads it with every read, types and
saves a file by tool calls in the session (watched by the engine's tree watch), saves, publishes and runs a Studio Script that
does the same, runs a Script file that must fail at a known step, drives the app through the MCP server, and for Eclipse creates
a project in a new workspace by a Script file. A second uiagent process (the witness, `uiagent.exe tree --watch`) records what
the app showed; the trees and the files on disk decide each test, not uiagent's own "passed". The settings
folders an app writes to regardless of its options (Windows Notepad's open tabs, Eclipse's `~\.eclipse`) are copied first and put
back after it closed; the report says when that happened.
