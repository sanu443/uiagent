# 12: Release tests for the work PC

**What to build:** `uiagent-tests.zip`: a PowerShell script that tests a downloaded `uiagent.exe` on the apps installed on that PC, and a short Markdown guide for the agent that runs it.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16.

**Blocked by:** 03 (The whole tree, and watching it). It doesn't use the pytest suite; it is its own PowerShell runner

**Status:** ready-for-agent

- [ ] From a folder with only the exe, the manual and the unpacked zip, one command runs everything on Windows PowerShell 5.1 and on PowerShell 7, without Python, the repo, admin rights or a changed execution policy
- [ ] It finds Notepad++, Windows Notepad and Eclipse by itself, and each path can also be given; one option picks an app
- [ ] For an editor: start, read the tree, type by `call` and by a Script, save; the witness and the file on disk confirm it. For Eclipse: create a project in a new workspace; the witness and the files confirm it
- [ ] It covers the version, the read commands, `call` with a session, a Script run, the MCP server, and a Script that must fail at the right step
- [ ] Exit 0 only if every test of every app found passed; a missing app is listed as skipped; no testable app means failure
- [ ] It writes one Markdown and one JSON report with the exe's version, each test's result, and for a failure what was expected, what was found and where the log is; the report holds no user name, home path or document text
- [ ] It runs in the background, touches no settings, documents or workspaces of the user, refuses to touch an app the user has open, and leaves no process behind, also after a failure
- [ ] The guide tells the agent the one command, the exit codes, how long it takes, what to send back, and what to never do
- [ ] It passes here from a clean folder; a deliberately broken expectation makes it fail
- [ ] The manual has a section on the release tests with the download commands
