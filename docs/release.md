# The release loop: home builds uiagent, the work PC downloads it

How uiagent gets from the home PC (Claude Code, the source) to the work PC (GitHub Copilot, vFlash), and how
a failure gets back. Replaces the earlier loop in which the work PC cloned the repo and ran from source
(that tested the checkout and the Python setup more than uiagent, and took a full procedure each time).

## The loop

```
home: Claude Code fixes code + AGENT_MANUAL.md, commits, pushes
      .\publish-release.ps1  ──► builds, stages, the gate on the staged files (suite + release tests)
                             ──► GitHub release `test-latest` (uiagent.zip, uiagent-tests.zip, AGENT_MANUAL.md, SHA256SUMS.txt)
work: Copilot: curl.exe the files, check SHA256SUMS, tar -xf the zip ──► uiagent.exe --version ──► the release tests
      (once per commit) ──► reads the manual ──► runs the test
      ──► "PASSED, commit <hash>" or a failure report (names-only: only project names hidden)
home ◄── the person reads it and pastes it into Claude Code with the fix prompt
```

The prompts: [prompts/copilot-test.md](prompts/copilot-test.md) (work) and
[prompts/claude-fix.md](prompts/claude-fix.md) (home). The operating manual the work PC reads:
[../AGENT_MANUAL.md](../AGENT_MANUAL.md). Claude Code always runs on the home PC, also when reached
remotely, so it builds and publishes itself; no CI is involved.

## Why a rolling GitHub release

- The repo is public, so a release asset has a fixed URL that needs no sign-in, no `gh`, no git:
  `https://github.com/sanu443/uiagent/releases/download/test-latest/<file>`. `curl.exe` and `tar.exe` (both
  built into Windows) fetch and unpack the build (one zip, about 23 MB); the source is never downloaded.
- The tag `test-latest` is replaced on every publish (deleted with its tag, created again at the new
  commit), so the URLs never change and the work prompt never needs editing. It is a pre-release, so it is
  not GitHub's "latest release".
- A separate binaries-only repository was considered: it adds a second repo to keep in step and gives
  nothing a release asset does not.
- Two exes of the same code, not two builds of different code: [The two exes](#the-two-exes). One folder, not one file:
  [The build](#the-build).

## The build

`build-exe.ps1` runs PyInstaller once on `build-exe.spec`: one **folder build** (`--onedir` shape), `dist\uiagent\`, holding
`uiagent.exe`, `uiagent-studio.exe` and `_internal\` (Python, pywinauto, uiagent's code and data files, the UIA bridge,
`workspace\apps`), which both exes share. An exe runs only with `_internal\` beside it, so the build is always moved, copied and
published as the whole folder (the release: one zip, [What is in a release](#what-is-in-a-release)). About 40 MB unpacked.

- **Why a folder, not one file:** start time, measured below. A one-file exe unpacks its ~16 MB into `%TEMP%` on every start
  (~1.5 s each time, and two processes per start); the folder build starts like a normal program.
- **What changed in the code with it:** the one-file shape still works if someone builds it (`frozen.ONEFILE` tells them apart:
  `unpacks_to_temp`). Only a one-file build ties its Python process to the unpacker (`background.end_with_unpacker`) and makes a
  detached child unpack its own copy (`background._detached_env`). `engine.START_TIMEOUT` and `sessions.START_TIMEOUT` stay 60 s:
  they only bound how long a start that never answers is waited for (an engine that exits is noticed at once), and a fresh install's
  first start is scanned by antivirus, which on a work PC can take far longer than here.
- **Who copies it:** the black-box Box copies `uiagent.exe` and `_internal\` into each test's folder
  ([blackbox-tests.md](blackbox-tests.md)); the release tests copy them into their work folder ([release-tests.md](release-tests.md)).
- **From source instead:** on a PC with Python 3.12+ and pywinauto, `py -m uiagent <command>` from a checkout (or `PYTHONPATH`
  set to it) does everything the exe does, and starts as fast. The release stays the frozen build: the work PC needs nothing
  installed.

### Start time

Measured on the home PC on 2026-12-16 (commit 4fbe84d), 10 starts each, median (min-max) in seconds. *Cold*: each start from a
fresh copy in a new folder that never ran (and a new data folder, so `app list` also starts the engine; antivirus scans the new
files). *Warm*: the same copy again after one start; for `app list` the engine already runs. Each run had its own `UIAGENT_*` data
folders and port 0. Recorded in ticket 04 of http-api (`.scratch/http-api/issues/04-cli-start-time-and-build.md`).

| Shape | `--version` cold | `--version` warm | `app list --json` cold | `app list --json` warm |
|---|---|---|---|---|
| one-file exe (before) | 10.31 (9.92-10.83) | 1.83 (1.64-2.02) | 15.06 (14.47-16.16) | 1.98 (1.87-2.32) |
| folder build (released) | 0.66 (0.62-0.77) | 0.31 (0.30-0.36) | 4.49 (4.11-5.57) | 0.66 (0.53-0.76) |
| `py -m uiagent` from source | 0.29 (0.24-0.33) | 0.24 (0.22-0.27) | 4.35 (4.05-5.86) | 0.42 (0.39-0.48) |

The folder build is 6x faster warm and 15x cold than the one-file exe, and close to running from source.

## The two exes

`build-exe.ps1` builds both exes in one PyInstaller run, from the same source and the same baked-in commit
(`uiagent/_buildinfo.py`), into one folder, so both exes always come from one commit:

| Exe | What it is | Who downloads it |
|---|---|---|
| `uiagent.exe` | A console program: every command, the MCP server, `test`. With no arguments it also opens Studio. The manual describes this one | The work PC (with the manual and the tests), and the release tests test it |
| `uiagent-studio.exe` | The same code as a window program (PyInstaller `--windowed`): a double-click opens Studio with no console window | A person at home. The work PC never does |

- **Which one it is.** The Studio exe's entry script (written by `build-exe.ps1`, built by `build-exe.spec`) sets `frozen.STUDIO_EXE` before anything else;
  `frozen.version_line` then says `studio exe` where `uiagent.exe` says `exe`. Otherwise the two `--version` lines are equal.
- **The same data and engine.** Both read `UIAGENT_STUDIO_DIR` (default `%LOCALAPPDATA%\uiagent\studio`) and take the one engine of
  that folder (`studio/engine.py`): Studio opened from either sees the apps, Scripts and chats made with the other, and a double-click
  while a command's engine runs opens a window on that engine.
- **No console, so it ends by itself.** An engine the Studio exe started for a person ends once no Studio window has used it for
  30 s and it is busy with nothing, or when no window came within 5 minutes (`engine.end_when_unused`). `uiagent engine stop`
  works too.
- **Its children.** Everything uiagent starts of itself goes through `frozen.self_command`, so under the Studio exe the MCP server of a
  chat and a Python Script also run as `uiagent-studio.exe`. A window program has working standard streams when its parent gives it
  pipes (so `mcp` over stdio and `--version | Out-String` work); with none, `frozen.windowed_stdio` points them at the null device.
- A build without Studio would save little: Studio's own files are a small part of `_internal\`, which is mostly Python and pywinauto.
  Each exe is about 7.5 MB (its own compressed copy of the Python code); everything else is shared.

## What is in a release

| Asset | Purpose | Size | Made by |
|---|---|---|---|
| `uiagent.zip` | The build folder, its files at the top of the zip: `uiagent.exe` (the headless exe: commands, MCP server, `test`; what the work PC runs), `uiagent-studio.exe` (Studio as a window, for a person; the work PC leaves it alone) and `_internal\`. Unpacked into a folder of its own (`tar -xf uiagent.zip -C <folder>`) | about 23 MB (40 MB unpacked) | `build-exe.ps1` ([The build](#the-build)): uiagent, Studio, pywinauto, the UIA bridge, and `workspace/apps` (so `uiagent.exe test <app>/<script>` finds the Scripts of that commit). The commit is baked in (`uiagent/_buildinfo.py`, generated and deleted by the build, never committed; `frozen.build_info`), and `--version` prints it. Zipped by `publish-release.ps1` |
| `AGENT_MANUAL.md` | The only documentation the work PC's agent has | about 0.1 MB | hand-written, committed at the repo root; changes in the same commit as the behavior it describes. Its reader has only this file and the exe, so it never points into the repo, and it names no app that only the work PC has (`tests/unit/test_manual.py`) |
| `uiagent-tests.zip` | The release tests: a PowerShell runner and its guide for the agent; the work PC runs it on the downloaded exe and sends back its report ([release-tests.md](release-tests.md)). They passed on these exact files at home first ([The gate](#the-gate)) | under 0.1 MB | `build-release-tests.ps1`, called by `publish-release.ps1` step 4 |
| `SHA256SUMS.txt` | SHA-256 of every other asset, to check a download | under 1 KB | `publish-release.ps1` |

Copilot CLI is not an asset: the release stays the same size, and `uiagent.exe provider install copilot` puts GitHub's pinned
`copilot-win32-x64.zip` (152 MB, checked by SHA-256) into the work PC's data folder once, or takes it with `--from` when
only a browser can download. Measured on 2026-12-16 (v1.0.127): 23 s to download, 9.3 s to install, of which 6.2 s is the
CLI's first start (it unpacks about 305 MB into its cache); later starts 0.2 s. Details and how to change the pinned
version: [copilot-cli.md](copilot-cli.md). Why it is not embedded: [research/copilot-cli-bundling.md](research/copilot-cli-bundling.md).

## `publish-release.ps1`

`.\publish-release.ps1 [-Tag test-latest] [-SkipTests] [-AllowUnpushed] [-StageOnly] [-SkipGate] [-Llm] [-RequiredApps A,B]`, in order:

1. Refuses a dirty tree or a HEAD that is not on `origin/<branch>` (the release must be a commit anyone can
   see), unless `-AllowUnpushed`.
2. `py -3 tests/parallel.py -n 10 tests/unit` (in 10 processes, [blackbox-tests.md](blackbox-tests.md#in-parallel); without the stdio handshake test, which needs visible windows); `-SkipTests` skips it.
3. `build-exe.ps1`, then `dist\uiagent\uiagent.exe --version` must show HEAD's short hash, and `dist\uiagent\uiagent-studio.exe --version`
   the same line with `studio exe`.
4. Stages in `.release\` (ignored by git): `dist\uiagent\` zipped as `uiagent.zip` (its files at the top), `uiagent-tests.zip`
   (`build-release-tests.ps1`), the manual and `SHA256SUMS.txt` of all three.
5. **The gate** ([below](#the-gate)): the staged files pass the release tests and the black-box suite, or `.release\` is removed
   and the script stops. `-StageOnly` stops after it, lists the staged files and the LLM group's line, and publishes nothing; it
   implies `-AllowUnpushed`. `-SkipGate` (only with `-StageOnly`) stages without the gate and says the files must never be published.
6. `gh release delete test-latest --cleanup-tag`, `gh release create test-latest --target <sha> --prerelease`, with all staged
   files; the release notes carry the gate's LLM line.
7. Downloads `uiagent.zip` back through its public URL and compares hashes.

Needs `gh` signed in with push rights (`gh auth status`). The URLs give 404 for the few seconds between
delete and create. **Publishing waits for the user's OK**: an agent runs `-StageOnly` and reports; the user publishes.

## The gate

What decides that a build may be published: tests of **the exact files staged**, not of `dist\`.

- `publish-release.ps1` copies `.release\` into a clean folder `dist\release-check\<time>\`, checks every file against
  `SHA256SUMS.txt`, unpacks `uiagent.zip` and `uiagent-tests.zip` there as the work PC does (AGENT_MANUAL.md, RELEASE TESTS), and
  checks that the unpacked `uiagent.exe --version` is the build's line.
- **The release tests** run from that folder with Windows PowerShell 5.1 (`uiagent-tests\run-tests.ps1`, results in
  `release-tests\`), then **the black-box suite** on the unpacked exe: `py -3 tests/parallel.py -n 4 tests/blackbox --exe <it> --report suite.json`
  (4 processes, [In parallel](blackbox-tests.md#in-parallel)) with `--llm-fake` (the LLM group on fakes, no LLM), or `--llm` with `-Llm` (a real LLM on both sides: it costs the plan; ticket 08
  of http-api counts the calls).
- **`release-gate.ps1`** reads both reports and prints `GATE: OPEN` or `GATE: CLOSED` with every reason. Open only when both
  reports name this build's `--version` line, no suite test failed, no suite test outside the LLM group was skipped (a skip there
  means an app or a tool was missing), and the release tests PASSED with every required app tested (`-RequiredApps`, default
  Notepad++ and Eclipse; Windows Notepad is tested when it is free, but a Notepad the user has open does not close the gate). It
  also prints one line on the LLM group: `with a real LLM on this build: N passed, M failed; K real LLM calls`, `on fakes (no LLM)
  ...`, or `not run on this build`. A skip in the LLM group (no `claude`, signed out) never closes it; the line says so.
- Closed: `.release\` is removed, so nothing can be published by mistake; the check folder keeps the reports and logs. Open: the
  copy of the build in the check folder is removed, the reports stay.
- Close Notepad++, Notepad and Eclipse first: the release tests skip an app the user has open.
- Times on this PC (2026-12-17): the release tests 1.6 minutes, the suite 8 minutes in 4 processes with the LLM group on fakes
  (115 tests; 27 minutes in one process).

**Which tests when.** Unit tests (`py -3 tests/parallel.py -n 10 tests/unit -q`, about 1 minute; 6 to 7 in one process): every change. A black-box group
(`--group X`, 0.2 to 6 minutes): a change in what it covers. The release tests alone (`run-tests.ps1 -Exe dist\uiagent\uiagent.exe`,
2 minutes): a change in them or in what the work PC runs. The gate (`publish-release.ps1 -StageOnly`, about 12 minutes): before
every publish, which reruns it anyway. The LLM group with a real LLM (`-Llm`, or `--group llm --llm`, 10 to 20 minutes and about 10
to 30 real calls): when chats, the manual's API sections or the agent's tools changed, and only with the user's OK. The acceptance
test ([below](#acceptance-test)): when commands, the manual or packaging changed, with the user's OK (real LLM calls).

## Release tests

The deterministic check of an exe on a PC's own apps, with no LLM and no person: [release-tests.md](release-tests.md).
The acceptance test below is the other kind: a new agent has to manage with the manual.

## Acceptance test

Before a release whose commands, manual or packaging changed: a new agent has to manage with the exe and the manual alone.

```powershell
.\build-exe.ps1
.\acceptance-test.ps1 -Folder C:\temp\uiagent-acceptance-1      # a folder that does not exist yet; 30 to 60 minutes
```

`acceptance-test.ps1` puts the build (`dist\uiagent\`: `uiagent.exe` with `_internal\`) and `AGENT_MANUAL.md` into that folder and starts a new `claude -p` there with the prompt in
[prompts/acceptance-test.md](prompts/acceptance-test.md): Notepad++ and Eclipse, each registered, driven in a session, given a
Script by a Claude chat, tested, published, run, a second Script written by hand, and driven over MCP, all in the background and
through the engine's HTTP API as the API-first manual describes (one read also from the command line).

- **What it can reach:** an environment built from nothing (PATH: Windows, PowerShell, the folder of `claude`; no Python, no
  repo), its own Studio, App Model, map and log folders, its own hidden desktop and port. `--restricted` keeps the user's settings,
  skills and memory out and the file tools inside the folder; the allow list is PowerShell (the API is called from it, with the
  manual's helper `api` kept in `api.ps1` in the folder), the build's MCP server and those files. The prompt forbids every other
  program and starting or closing an app outside uiagent; the transcript shows whether it kept to that.
- **Judging it:** exit 0 is the agent's own claim. Read `<folder>.report.md` (its STUCK list) and `<folder>.transcript.jsonl` (every call and
  answer), and check that Notepad++'s settings in `%APPDATA%` and the user's Eclipse workspaces are unchanged.
- **When it got stuck:** fix the manual or the exe, build, start a new agent in another folder. Never help the one that runs.
- Notepad++ and Eclipse must be closed and `claude` signed in. The test uses the Claude account (its own turns and the chats'):
  **one run is one agent session** (one `claude -p`, sonnet, 30 to 60 minutes, typically 150 to 300 model calls inside it) **plus
  Studio's chat turns** (task 3, two apps: about 2 to 6 turns each, each a `claude -p` message). Run it only with the user's OK.
- It leaves its folder (an Eclipse workspace, settings, data). Eclipse also writes outside it: [limitations.md](limitations.md).

`tests/unit/test_manual.py` keeps the manual complete between such tests: [manual.md](manual.md).

## Privacy in this loop

The work report is written in **names-only** mode (`--names-only`, `UIAGENT_LOG_NAMES_ONLY=1`;
`uiagent/runlog.py`): only the terms in the work PC's `%LOCALAPPDATA%\uiagent\local\redact.txt` and secrets
are hidden. Paths, user and host names and vFlash's UI text stay, because hiding them removed the evidence
needed to fix failures. Project values (project file path) live in `%LOCALAPPDATA%\uiagent\local\params.json`
on the work PC and reach a Script through `uiagent test --params-file`. Neither file is in the repo or the
release. The standard and strict modes remain for other uses ([run-log.md](run-log.md)).

## Checks

`tests/unit/test_runlog.py`: names-only mode, secrets in every mode, the default redact file,
`test --names-only --params-file`, `--version` (also which exe it is) and standard streams of the window exe.
`tests/unit/test_engine.py`: the Studio exe's engine ending after its last window. `tests/integration/test_studio_exe.py`
(`UIAGENT_EXE` = the built `dist\uiagent\uiagent.exe`, the Studio exe next to it): one build, a window program and a console program, the same
data and engine both ways, MCP over stdio from the Studio exe. The build and publish themselves are checked by
`publish-release.ps1` steps 3, 5 and 7; `.\publish-release.ps1 -StageOnly` checks them up to the gate.
`tests/unit/test_release_gate.py`: the gate's decision on made-up reports; `tests/blackbox/test_suite.py`: the suite's `--report`. `tests/unit/test_background.py`:
only a one-file build unpacks itself (`frozen.unpacks_to_temp`), and a folder build is neither tied to its parent nor told to unpack.
