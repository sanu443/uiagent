# The release loop: home builds the exe, the work PC downloads it

How uiagent gets from the home PC (Claude Code, the source) to the work PC (GitHub Copilot, vFlash), and how
a failure gets back. Replaces the earlier loop in which the work PC cloned the repo and ran from source
(that tested the checkout and the Python setup more than uiagent, and took a full procedure each time).

## The loop

```
home: Claude Code fixes code + AGENT_MANUAL.md, commits, pushes
      .\publish-release.ps1  ──► GitHub release `test-latest` (uiagent.exe, AGENT_MANUAL.md, SHA256SUMS.txt)
work: Copilot: curl.exe the two files ──► uiagent.exe --version ──► reads the manual ──► runs the test
      ──► "PASSED, commit <hash>" or a failure report (names-only: only project names hidden)
home ◄── the person reads it and pastes it into Claude Code with the fix prompt
```

The prompts: [prompts/copilot-test.md](prompts/copilot-test.md) (work) and
[prompts/claude-fix.md](prompts/claude-fix.md) (home). The operating manual the work PC reads:
[../AGENT_MANUAL.md](../AGENT_MANUAL.md). Claude Code always runs on the home PC, also when reached
remotely, so it builds and publishes itself; no CI is involved.

## Why a rolling GitHub release

- The repo is public, so a release asset has a fixed URL that needs no sign-in, no `gh`, no git:
  `https://github.com/sanu443/uiagent/releases/download/test-latest/<file>`. One `curl.exe` command (built
  into Windows) fetches just the exe (about 16 MB); the source is never downloaded.
- The tag `test-latest` is replaced on every publish (deleted with its tag, created again at the new
  commit), so the URLs never change and the work prompt never needs editing. It is a pre-release, so it is
  not GitHub's "latest release".
- A separate binaries-only repository was considered: it adds a second repo to keep in step and gives
  nothing a release asset does not.
- One exe serves both uses: with arguments it is the command line and MCP server, with none it opens Studio.
  A separate build without Studio would save little (Studio's own files are a small part of the 16 MB, which is
  mostly Python and pywinauto) and would be a second artifact to keep in step.

## What is in a release

| Asset | Made by |
|---|---|
| `uiagent.exe` | `build-exe.ps1` (PyInstaller one-file): uiagent, Studio, pywinauto, the UIA bridge, and `workspace/apps` (so `uiagent.exe test <app>/<script>` finds the Scripts of that commit). The commit is baked in (`uiagent/_buildinfo.py`, generated and deleted by the build, never committed; `frozen.build_info`), and `uiagent.exe --version` prints it |
| `AGENT_MANUAL.md` | hand-written, committed at the repo root; changes in the same commit as the behavior it describes. Its reader has only this file and the exe, so it never points into the repo, and it names no app that only the work PC has (`tests/unit/test_manual.py`) |
| `uiagent-tests.zip` | `build-release-tests.ps1`: the release tests, a PowerShell runner and its guide for the agent; the work PC runs it on the downloaded exe and sends back its report ([release-tests.md](release-tests.md)). Published by the release script from ticket 11 of exe-blackbox-tests on |
| `SHA256SUMS.txt` | `publish-release.ps1` |

Copilot CLI is not in a release yet. How it can come with uiagent (license, download vs embedding, its config and updates,
sign-in for personal, EMU, GHE.com and GHE Server accounts, corporate blocks and proxies) is researched in
[research/copilot-cli-bundling.md](research/copilot-cli-bundling.md).

## `publish-release.ps1`

`.\publish-release.ps1 [-Tag test-latest] [-SkipTests] [-AllowUnpushed]`, in order:

1. Refuses a dirty tree or a HEAD that is not on `origin/<branch>` (the release must be a commit anyone can
   see), unless `-AllowUnpushed`.
2. `py -3 -m pytest tests/unit` (without the stdio handshake test, which needs visible windows).
3. `build-exe.ps1`, then `dist\uiagent.exe --version` must show HEAD's short hash.
4. Stages exe, manual and checksums in `.release\` (ignored by git).
5. `gh release delete test-latest --cleanup-tag`, `gh release create test-latest --target <sha> --prerelease`.
6. Downloads the exe back through the public URL and compares hashes.

Needs `gh` signed in with push rights (`gh auth status`). The URLs give 404 for the few seconds between
delete and create.

## Release tests

The deterministic check of an exe on a PC's own apps, with no LLM and no person: [release-tests.md](release-tests.md).
The acceptance test below is the other kind: a new agent has to manage with the manual.

## Acceptance test

Before a release whose commands, manual or packaging changed: a new agent has to manage with the exe and the manual alone.

```powershell
.\build-exe.ps1
.\acceptance-test.ps1 -Folder C:\temp\uiagent-acceptance-1      # a folder that does not exist yet; 30 to 60 minutes
```

`acceptance-test.ps1` puts `dist\uiagent.exe` and `AGENT_MANUAL.md` into that folder and starts a new `claude -p` there with the prompt in
[prompts/acceptance-test.md](prompts/acceptance-test.md): Notepad++ and Eclipse, each registered, driven by commands, given a
Script by a Claude chat, tested, published, run, and driven over MCP, all in the background.

- **What it can reach:** an environment built from nothing (PATH: Windows, PowerShell, the folder of `claude`; no Python, no
  repo), its own Studio, App Model, map and log folders, its own hidden desktop and port. `--restricted` keeps the user's settings,
  skills and memory out and the file tools inside the folder; the allow list is `.\uiagent.exe`, its MCP server and those files.
- **Judging it:** exit 0 is the agent's own claim. Read `<folder>.report.md` (its STUCK list) and `<folder>.transcript.jsonl` (every call and
  answer), and check that Notepad++'s settings in `%APPDATA%` and the user's Eclipse workspaces are unchanged.
- **When it got stuck:** fix the manual or the exe, build, start a new agent in another folder. Never help the one that runs.
- Notepad++ and Eclipse must be closed and `claude` signed in. The test uses the Claude account (its own turns and the chats').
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
`test --names-only --params-file`, `--version`. The build and publish themselves are checked by
`publish-release.ps1` steps 3 and 6.
