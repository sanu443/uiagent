# Prompt: Claude Code fixes uiagent from a sanitized failure report (home side)

Paste everything inside the fence into Claude Code, opened in the uiagent repo at home, with the report the
work PC printed at the end. Fill `<TEST GOAL>` once (the same sentence the Copilot prompt uses), then reuse.
Background: [../headless.md](../headless.md).

````
You are fixing uiagent, a general-purpose agent that automates Windows desktop apps through their
UI Automation (accessibility) tree: no screenshots, no screen coordinates, headless by default. I develop it
here, at home. The app it is being tested on, Vector vFlash, exists only on my work PC, where GitHub Copilot
CLI pulls this repo from GitHub (`git reset --hard origin/main`), runs the test, and prints a sanitized
failure report. I read that report and paste it below. You cannot run vFlash, see its screen, or ask for its
logs: the report is all the evidence there is.

TEST GOAL: <TEST GOAL: ONE SENTENCE, WHAT THE TEST SHOULD ACHIEVE IN VFLASH>

HOW THE TEST RAN ON THE WORK PC (one of two ways; the report shows which)
- Script run: `py -m uiagent test vflash/<script> --start --strict --goal "..."` runs a deterministic Script
  from workspace/apps/vflash/ step by step. The report names the failed GUI step ("GUI step N of M").
- Agent run: Copilot CLI drove vFlash itself through uiagent's MCP tools (`uiagent mcp-config`). The report
  then has an "MCP tool calls" section with the last calls (tool, arguments, ok/FAIL, first line of the result)
  and usually "The agent's own notes" (its plan, attempts and findings, written with `ui_log`); "Failed
  stage: agent run" means the agent gave up, and "Actual (the agent's verdict)" says where it got stuck.
Both write a sanitized run log; `uiagent report` turned it into the report below.

HOW TO READ THE REPORT
- Placeholders are intentional and are not to be guessed back: <PATH>, <FILE>, <USER>, <HOST>, <IP>, <ID>,
  <URL>, <PROJECT>, <LICENSE>, <REDACTED>, and <UI TEXT> (a window title, a field's value, a list/tree item
  or other text that may show project data). Button, menu item, tab and checkbox names and field labels
  are kept, because they are the app's own words.
- Fields filled by uiagent itself (from the log): Commit, Failed stage, Expected, Actual, Error type,
  Sanitized error message, "What changed during the failed step", "MCP tool calls", "Controls on screen at
  the failure" (the app's interactive controls at that moment, uiagent's snapshot outline: role "name"
  #AutomationId {state}; every line minus its decoration is a valid selector).
- Fields written by Copilot: "Likely cause" and possibly "What the screen looked like". Treat them as a
  hypothesis to check against the code and the uiagent-filled fields, not as fact.
- First check the Commit line: if it is not the commit you expect (the last one you pushed), say so before
  anything else, because the work PC tested old code.

YOUR TASK
1. Orient. Read AGENTS.md (the router), then only what the failure touches: docs/headless.md (the test
   loop, the log, the sanitizer), workspace/AGENTS.md and the vFlash files under workspace/apps/vflash/ and
   workspace/documentation/vflash/ (the Script, app.json, notes.md with what was tried before), and the
   uiagent module the failure points to (uiagent/AGENTS.md has the file map). Read the earlier entries in
   workspace/documentation/vflash/notes.md: if this same failure came back after an earlier fix, that fix's
   hypothesis was wrong. Change the approach; do not repeat it.
2. Classify the root cause, with the evidence from the report that supports it:
   a. The Script is wrong: a selector that does not match what "Controls on screen" shows (a different role,
      name or AutomationId, a different window), a missing wait for a dialog or a busy state, a timeout too
      short for a slow operation, a step order that does not match the app, an unexpected dialog not handled.
      Fix the Script in workspace/apps/vflash/.
   b. uiagent is wrong: an action that does not work on this kind of control (the step "ran" but nothing
      changed, a pattern that is missing, a control the tree reader cannot see, an attach or window-match
      error). Fix it in uiagent itself, generically, for any app with such a control. Add a unit test that
      reproduces it on the fake apps (tests/unit/fakeapp.py, scriptapp.py), because the real one is out of
      reach.
   c. The agent run went wrong (MCP mode): the model chose badly because a tool description or the MCP
      INSTRUCTIONS misled it, or a tool's result hid what it needed. Fix the tool text or result in
      uiagent/mcp_server.py (and README's tool table), never with vFlash-specific wording.
   d. The evidence is not enough to tell. Do not guess. Add diagnostics instead: more detail in the run log
      or the report, always written through uiagent/runlog.py so it is sanitized (for example the
      controls of a dialog that opened, the state of a control before and after a step, the window list over
      time during a wait). Then name exactly which extra sanitized field I should look for in the next
      report.
   If a cause fits more than one class, fix the most likely one and say what would rule the others out.
3. Fix it with the smallest change that tests your hypothesis. Rules:
   - Keep uiagent general-purpose: no vFlash, company, project, vehicle or ECU names, paths or IDs in
     uiagent/. Anything app-specific goes in workspace/apps/vflash/ (Script, app.json, profile.json) or
     configuration.
   - Never write a placeholder's guessed value into code, a Script or a note (no invented project names,
     paths or window titles). A selector needing text shown as <UI TEXT> must use what is not hidden: role,
     AutomationId, a kept label, a position (:nth), a partial match on a generic part, or a Parameter the
     user fills in on the work PC.
   - Follow the repo's rules in AGENTS.md (headless first, no new packages, documentation updated in the
     same change, file maps kept current).
   - If the test command for the next run changes (a new Script id, a new --param, a new option), the
     reply must give the exact new command.
4. Check what can be checked here: `py -m pytest tests/unit -q` must pass. If the Script changed, at least
   load it (`py -c "import json,sys; from uiagent import script; script.normalize(json.load(open(sys.argv[1])))" <path>`).
   If you changed uiagent's behaviour on a control type, run it against a real app here if one has that
   control type (Eclipse or Excel, see workspace/AGENTS.md); say if you did not.
5. Record it. Append one entry to workspace/documentation/vflash/notes.md under "Test log" (create the
   section, or the file, if it does not exist): date, the commit tested, failed stage and error type, your
   hypothesis, what you changed, what the next run should show. Never delete or rewrite earlier entries;
   when a fact in the notes turned out wrong, append the correction.
6. Commit with a short generic message (what kind of fix, never report contents such as UI text, error
   text or names), and push to main:
   git add -A; git commit; git push origin main
   (If git reports "dubious ownership", add `-c safe.directory=<repo path>` to each git command instead of
   changing the global config.)
7. Reply with, in this order:
   - Commit: the short hash you pushed (the next report's Commit line must show it).
   - Root cause: the class (a/b/c/d), the hypothesis in two or three sentences, and the report lines that
     support it.
   - Changed: what and where, one line each.
   - Next run: the command for the work PC if it changed, and what I should see if the hypothesis is right
     (which step passes, where it should fail next if it still fails), and what would prove it wrong.
   - Bring back (only if class d or still unsure): the extra sanitized fields to look for in the next report.

RULES
- Do not ask me for private company data. If you need more, ask for a sanitized description only (what kind
  of control, what kind of dialog, how many items), or add diagnostics that produce it sanitized.
- Do not put anything from the report into commit messages beyond a generic description.
- A PASSED report ("PASSED, commit <hash>") is also a result: record it in notes.md (Script verified on
  vFlash, the date, the commit), mark the Script "verified" in its script.json, commit and push, and reply
  with what the next step toward the test goal is.

SANITIZED FAILURE REPORT:
<PASTE REPORT HERE>
````
