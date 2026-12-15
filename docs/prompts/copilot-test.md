# Prompt: GitHub Copilot CLI runs a uiagent test on the work PC

Paste everything inside the fence into Copilot CLI on the work PC, opened in the uiagent clone. Fill the
SETTINGS once, then reuse. It pulls the latest code, runs one test, and prints either `PASSED, commit <hash>`
or the sanitized failure report, which you read and paste into Claude Code with
[claude-fix.md](claude-fix.md). Background: [../headless.md](../headless.md).

Two kinds of test, chosen by `Mode`:
- `script`: a deterministic Script from `workspace/apps/<app>/` runs step by step (`uiagent test`).
- `agent`: a second Copilot run drives the app itself through uiagent's MCP tools to reach the goal. It
  writes its plan, attempts and verdict into the run log with `ui_log`, so the report also says what it was
  trying when it got stuck.

Both write the sanitized run log under `%LOCALAPPDATA%\uiagent\logs\`, outside the repo, so `git reset --hard`
never touches it.

````
You are running one uiagent test on this PC. Follow the steps in order. Do not skip steps and do not do
anything that is not listed. If a step fails in a way these instructions do not cover, STOP and tell me what
happened, without paths, user, host or project names.

SETTINGS (fixed, do not change):
- Repo folder: <PATH TO THE UIAGENT CLONE>
- Branch: main
- Mode: <script | agent>
- Script (Mode script): <app>/<script id>, e.g. vflash/<script id>
- Script parameters (Mode script, may be empty): <--param name=value ...>
- App window (Mode agent): <a regex matching the app's main window title, e.g. vFlash>
- Test goal: <ONE SENTENCE: WHAT THE TEST SHOULD ACHIEVE IN THE APP>
- Redact file: <PATH TO A TEXT FILE OUTSIDE THE REPO with project, vehicle, ECU and customer names, one per line>

NEVER run: git clean, git push, git commit, or any command that deletes files. Never open, print or copy the
files under %LOCALAPPDATA%\uiagent\logs yourself: only `uiagent report` reads them.

STEP 1: GET THE LATEST CODE (GitHub is the source of truth; local changes to tracked files are overwritten)
  cd <Repo folder>
  git fetch origin
  git checkout main
  git reset --hard origin/main
  git log -1 --oneline
Remember the last line. If a git command reports "dubious ownership", repeat it with
`-c safe.directory=<Repo folder>` after `git`. If any command fails otherwise, STOP and show the error.

STEP 2: CHECK THAT UIAGENT LOADS
  py -m uiagent windows
It must print a list of windows. If it fails, go to STEP 5 with failed stage "build" and the error's last line.

STEP 3 (Mode script): RUN THE SCRIPT
  py -m uiagent test <Script> <Script parameters> --start --strict --redact "<Redact file>" --goal "<Test goal>"
Exit code 0: reply only "PASSED, commit <line from STEP 1>" and stop.
Exit code 1 or 2: it has already printed the failure report (it starts with "# Failure report"). Go to STEP 5.

STEP 3 (Mode agent): LET A SECOND AGENT TRY THE GOAL THROUGH UIAGENT
  py -m uiagent mcp-config --strict --redact "<Redact file>" --out "$env:TEMP\uiagent-mcp.json"
  copilot -p "<AGENT TASK, below>" --additional-mcp-config "@$env:TEMP\uiagent-mcp.json" --disable-builtin-mcps --allow-tool uiagent
where <AGENT TASK> is this text with the settings filled in:
  "Use only the uiagent tools. Attach to the window matching <App window> (ui_attach), then reach this goal:
   <Test goal>. Call ui_log(kind=plan) first with your approach, ui_log(kind=step) before each new attempt,
   ui_log(kind=finding) for anything you learn about the app, and end with ui_log(kind=result, ok=true or
   false, text=why). Never press a control that writes to a device or deletes data (Flash, Program,
   Download, Delete, Erase and the like) unless the goal asks for exactly that. Give up after 40 tool calls
   without progress and log the result as ok=false."
Do not judge the run from its chat output. Go to STEP 4.

STEP 4 (Mode agent): THE REPORT FROM THE LOG
  py -m uiagent report --goal "<Test goal>"
If it prints "- Result: PASSED", reply only "PASSED, commit <line from STEP 1>" and stop.
Otherwise go to STEP 5.

STEP 5: FINISH THE FAILURE REPORT
Take the report uiagent printed ("# Failure report" and everything after it). Do not rewrite the fields
uiagent filled. Only replace these two:
- "Likely cause": two or three sentences, your best explanation (wrong control, wrong timing, an unexpected
  dialog, a control that ignored the action, a wrong window).
- "What the screen looked like", if it still says <one or two sentences ...>: describe the window state in
  generic terms.
For failed stage "build", write the report yourself in the same template.
Use only placeholders for anything private: <PATH>, <USER>, <HOST>, <IP>, <PROJECT>, <ID>, <LICENSE>,
<UI TEXT>; generic labels such as OK, Cancel, Start may stay. When unsure, write <REDACTED>.

STEP 6: SELF-CHECK
uiagent printed "self-check:" lines on stderr if any line still looks private. Fix those lines. Then read the
report yourself for slashes or backslashes, "@", dotted numbers and capitalized names that are not generic
labels, and replace them.

STEP 7: SHOW ME
Print the full report in your reply. Do not save it, push it, upload it or send it anywhere.
````
