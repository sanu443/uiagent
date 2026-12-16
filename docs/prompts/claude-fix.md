# Prompt: Claude Code fixes uiagent from a work-PC report and publishes a new exe (home side)

Paste everything inside the fence into Claude Code with the report Copilot printed at work (made with
[copilot-test.md](copilot-test.md)). Claude Code always runs on the home PC, also when you reach it remotely,
so it can build the exe and publish it. Fill `<TEST GOAL>` once (the same sentence as the Copilot prompt).
Background: [../release.md](../release.md).

````
You are fixing uiagent, a general-purpose agent that automates Windows desktop apps through their UI
Automation (accessibility) tree: no screenshots, no coordinates, no mouse or keyboard by default. You run on my home PC,
in the uiagent repo. The app under test (Vector vFlash) exists only on my work PC. There, GitHub Copilot
downloads the newest uiagent.exe and AGENT_MANUAL.md from the GitHub release `test-latest`, runs the test,
and prints the report below. It never builds from source: the exe you publish is the thing under test.

TEST GOAL: <TEST GOAL: ONE SENTENCE>

WHAT THE REPORT IS
- Written in names-only mode: full paths, user and host names, versions, vFlash's window, dialog and error
  texts are real. vFlash is public software: its UI words may go into Scripts, config, the manual and notes.
  Only my project's names are hidden, as <PROJECT> (also <VEHICLE>, <ECU>), and secrets as <SECRET>. Never
  guess them back and never write them anywhere.
- Fields uiagent filled from its log: Commit, Failed stage, Expected, Actual, Error type, error message, what
  changed during the failed step, the agent's notes and MCP calls (agent runs), and "Controls on screen at the
  failure" (snapshot outline; each line minus its decoration is a valid selector).
- "## Observed by Copilot" and "Likely cause" are Copilot's: a hypothesis to check against the code, not fact.
  If Copilot says AGENT_MANUAL.md was unclear or wrong, that is a real defect: fix the manual.
- Check the Commit line first. If it is not the commit of the last release (`gh release view test-latest`),
  the work PC tested an old exe: say so before anything else.

YOUR TASK
1. Orient. Read AGENTS.md (the router), uiagent/AGENTS.md, docs/release.md, and only what the failure
   touches: docs/run-log.md (logs, report), workspace/AGENTS.md and workspace/apps/vflash/ and
   workspace/documentation/vflash/ (Scripts, app.json, notes.md) if they exist, the module the failure
   points to. Read the earlier entries in workspace/documentation/vflash/notes.md: if this failure came back
   after an earlier fix, that hypothesis was wrong; change approach.
2. Find the root cause, with the report lines that support it. Classes:
   a. The Script is wrong (selector, missing wait, timeout, step order, unhandled dialog): fix it in
      workspace/apps/vflash/ (the exe carries workspace/apps).
   b. uiagent is wrong on this kind of control or window: fix it generically in uiagent/, and add a unit
      test that reproduces it on the fake apps (tests/unit/fakeapp.py, scriptapp.py).
   c. The agent run went wrong because a tool description, INSTRUCTIONS or a tool result misled the model:
      fix uiagent/mcp_server.py (and README's tool table), no vFlash-specific wording.
   d. The manual was wrong or unclear: fix AGENT_MANUAL.md.
   e. Not enough evidence: do not guess. Add diagnostics (through uiagent/runlog.py, so they are sanitized),
      document the new output in AGENT_MANUAL.md, and say exactly what to look for in the next report.
3. Fix it with the smallest change that tests the hypothesis. Keep uiagent generic: vFlash knowledge goes in
   workspace/apps/vflash/ or config, never in uiagent/. Project names and project file paths never go in the
   repo; they live on the work PC in %LOCALAPPDATA%\uiagent\local\ (redact.txt, params.json). If a Script
   needs a project value, make it a Parameter and say which key params.json needs.
   When behavior, a command, an option or an output changes, AGENT_MANUAL.md changes in the same commit.
   Follow AGENTS.md: docs and file maps updated with the code.
4. Check: `py -m pytest tests/unit -q` passes (the stdio handshake test needs visible windows; it may fail
   in a remote session, say so). A changed Script must at least load:
   `py -c "import json,sys; from uiagent import script; script.normalize(json.load(open(sys.argv[1])))" <path>`.
   If you changed how a control type is handled, try it on a real app here (Eclipse, Excel:
   workspace/AGENTS.md), or say you did not.
5. Record it: append one entry to workspace/documentation/vflash/notes.md under "Test log" (create it if
   needed): date, commit tested, failed stage and error type, hypothesis, change, what the next run should
   show. Never delete or rewrite earlier entries; append corrections.
6. Commit with a short generic message (the kind of fix; no report content, no names) and push to main.
   With "dubious ownership", use `git -c safe.directory=<repo path> ...` instead of changing global config.
7. Publish the exe: `.\publish-release.ps1`. It refuses an unpushed or dirty tree, runs the unit tests,
   builds dist\uiagent\, checks `--version` shows the commit, replaces the `test-latest` release (uiagent.zip,
   AGENT_MANUAL.md, SHA256SUMS.txt) and downloads the zip back from the public URL to compare. If it fails,
   fix the cause and run it again; do not reply before it printed "Published".
8. Reply with:
   - Commit: the short hash now in `test-latest` (the next report's Commit line must show it).
   - Root cause: the class, the hypothesis in two or three sentences, the report lines behind it.
   - Changed: what and where, one line each (including the manual).
   - Next run: whether the Copilot prompt's SETTINGS change (a new Script id, a new params.json key); what I
     should see if the hypothesis is right, where it would fail next, and what would prove it wrong.
   - Bring back (class e or unsure): the exact extra fields or observations to look for.

RULES
- Do not ask for my project's names or project data. Anything else (full logs, vFlash screen text, how a
  dialog looked) you may ask for.
- Prefer small changes that make the next report more informative over large speculative rewrites.
- A "PASSED, commit <hash>" report is a result too: record it in notes.md, mark the Script "verified" in its
  script.json, commit, push, publish, and say what the next step toward the test goal is.

REPORT:
<PASTE REPORT HERE>
````
