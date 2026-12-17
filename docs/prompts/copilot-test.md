# Prompt: GitHub Copilot runs a uiagent test on the work PC

Paste everything inside the fence into GitHub Copilot on the work PC (Copilot CLI, or Copilot Chat in agent
mode). Fill the SETTINGS once, then reuse it unchanged. It downloads the newest release (exe + manual, no
source, no build), checks it against `SHA256SUMS.txt`, runs the release's own tests (`uiagent-tests.zip`, Mode
script and agent: once per new commit), then one test, and prints either `PASSED, commit <hash>` or a failure report. You read the
report, then paste it into Claude Code at home with [claude-fix.md](claude-fix.md).
Background: [../release.md](../release.md).

One-time setup on the work PC (by hand, not by Copilot): create `%LOCALAPPDATA%\uiagent\local\redact.txt`
with the project's names (one per line, see AGENT_MANUAL.md "LOCAL CONFIGURATION"), and `params.json` there
if the Script needs project values such as the project file path.

````
You are running one uiagent test on this PC. Follow the steps in order. If a step fails in a way these
instructions and the manual do not cover, STOP and tell me what happened, with the full error text.

You have full access to this PC for this test: you may start and operate the app, read its windows and read
local files. Nothing you see needs hiding from me. Only the final report has one redaction rule (STEP 5).

SETTINGS (fixed):
- Download folder: %LOCALAPPDATA%\uiagent\bin
- Release: https://github.com/sanu443/uiagent/releases/download/test-latest/  (files: uiagent.zip, AGENT_MANUAL.md,
  uiagent-tests.zip, SHA256SUMS.txt)
- Local config (never uploaded): %LOCALAPPDATA%\uiagent\local\  (redact.txt, params.json)
- Mode: <script | agent>
- Script (Mode script): <app>/<script id, or the full path of a script.json>
- App window (Mode agent): <a regex matching the app's main window title, e.g. vFlash>
- Test goal: <ONE SENTENCE: WHAT THE TEST SHOULD ACHIEVE IN THE APP>

NEVER: build uiagent from source, push to GitHub, upload anything, install software, change redact.txt or
params.json, or delete files outside the download folder. Never press a control that writes to an ECU or
deletes data unless the test goal asks for exactly that.

STEP 1: GET THE LATEST RELEASE AND CHECK IT
  $b = "$env:LOCALAPPDATA\uiagent\bin"
  foreach ($f in 'uiagent.zip','AGENT_MANUAL.md','SHA256SUMS.txt') { curl.exe -fL --retry 3 --create-dirs -o "$b\$f" "https://github.com/sanu443/uiagent/releases/download/test-latest/$f" }
  foreach ($l in Get-Content "$b\SHA256SUMS.txt") { $h, $n = $l -split '\s+', 2
    if ((Test-Path "$b\$n") -and (Get-FileHash "$b\$n" -Algorithm SHA256).Hash -ne $h) { throw "$n does not match SHA256SUMS.txt" } }
  Remove-Item "$b\_internal" -Recurse -Force -ErrorAction SilentlyContinue
  tar.exe -xf "$b\uiagent.zip" -C $b
  & "$b\uiagent.exe" --version
A file that does not match SHA256SUMS.txt: download once more; a second mismatch is a failure at stage "download".
Remember the line --version prints (the commit). If the download or unpacking fails because the exe is in use, close the
uiagent process you or an earlier session started and retry once. Any other failure: go to STEP 5 with failed
stage "download" or "start" and the full error.

STEP 2: READ THE MANUAL
Read %LOCALAPPDATA%\uiagent\bin\AGENT_MANUAL.md completely. It says how to operate the exe (its engine's HTTP API
first, then the commands), how Copilot signs in, and how the report works. Follow it; where it and this prompt
disagree, this prompt wins.

STEP 2b: THE RELEASE TESTS (once per commit; skip if you already sent their report for this --version line)
Follow AGENT_MANUAL.md, section RELEASE TESTS, exactly: it downloads the release into its own folder, checks the
checksums, unpacks uiagent-tests.zip and runs it (about 2 minutes, more on a slow PC; give it a timeout of 40 minutes). Then read
uiagent-tests\GUIDE.md. Keep the whole report.md and the exit code for your reply. Exit 0: go on with STEP 3.
Exit 1 or 2: reply with report.md and the exit code, nothing else, and stop: the build is not fit to test with.

STEP 3 (Mode script): RUN THE SCRIPT
Make sure the app is closed or at its start screen, with no dialogs open. Then run exactly this (it adds
--params-file only when that file exists):
  $u = "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe"
  $p = "$env:LOCALAPPDATA\uiagent\local\params.json"
  $opt = @(); if (Test-Path $p) { $opt = @('--params-file', $p) }
  & $u test <Script> --start --names-only --goal "<Test goal>" @opt
  "exit=$LASTEXITCODE"
Exit code 0: reply only "PASSED, commit <--version line>" (and the release tests' report.md if STEP 2b ran) and stop.
Exit code 1 or 2: it printed the failure report ("# Failure report" and after). Go to STEP 4.

STEP 3 (Mode agent): LET A SECOND COPILOT RUN TRY THE GOAL THROUGH UIAGENT
Make sure the app is running and at its start screen, with no dialogs open. Then follow AGENT_MANUAL.md,
"COPILOT, Way 1", with --names-only, the task template from "The task to give the agent", the App window and
the Test goal above. Do not judge the run by its chat answer. Then:
  & "$env:LOCALAPPDATA\uiagent\bin\uiagent.exe" report --goal "<Test goal>"
If it prints "- Result: PASSED": reply only "PASSED, commit <--version line>" and stop. Otherwise go to STEP 4.

STEP 4: WHAT ONLY YOU SAW
Below the report uiagent printed, add a section "## Observed by Copilot" with:
- What the app window and any dialogs showed at the failure: titles, texts, which controls were enabled,
  disabled or focused.
- Timings you noticed (did a step need longer than its timeout?).
- Whether AGENT_MANUAL.md was unclear, wrong or missing something you needed. Name the section. This is a
  valid failure cause.
- Likely cause: your best explanation. What I would try next: one or two ideas.
Then replace "Likely cause" in the report with yours. Do not change the other fields uiagent filled.

STEP 5: THE ONE REDACTION RULE
Paths, user names, host names, versions, the app's menu, dialog and error texts all stay as they are: the
developer needs them. Only the project's own names must not appear: every term in
%LOCALAPPDATA%\uiagent\local\redact.txt, and any customer, vehicle or ECU name that clearly belongs to the
project, becomes <PROJECT>. Tokens, passwords and license keys become <SECRET>.
uiagent already did this for what it printed (its "self-check:" lines on stderr list what it still found).
Now search your whole reply, including your own section, for each redact.txt term and fix every hit.
For a failure before uiagent ran (download, start, sign-in), write the report yourself in the manual's
FAILURE REPORT template.

STEP 6: SHOW ME
Print the full report in your reply, starting with "# Failure report". Do not save it, push it or upload it.
````
