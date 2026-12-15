# Spec: an agent writes, tests and hands over a deterministic Script (proved on Eclipse and Excel)

Status: ready-for-agent
Date: 2026-12-15

## Problem Statement

I want to automate repetitive work in desktop programs, mainly Vector vFlash, by talking to an agent. I
describe a task, we agree on the exact steps, and the agent writes the Script, tests it on the real app
until it is sure it works, and gives it to me. From then on the Script runs with **no LLM**: same steps,
same result, every time.

uiagent already has most of the parts: Script chats in Studio, step-list Scripts, Test runs, Publish,
headless UIA actions. Nobody has proved the whole path end to end on a real app, though, and its only
real target so far is Eclipse. I can't tell whether the tricks that make Eclipse work are Eclipse-specific
(for example the native menu bar) or would also work on vFlash, which no agent can test because it needs
a licence. I'm also unsure whether a ready-made tool (Microsoft UFO², Power Automate Desktop) would do this
better than my own, and I need that settled with evidence rather than worry.

## Solution

Claude Code plays the Author with no browser. It talks to Studio's HTTP API exactly as the Studio page
does, and holds a real Script chat with the same agent a person would get (the Copilot or Claude
provider, with uiagent's MCP tools). In that chat they agree on the steps of a task. The agent uses the
MCP tools to look at the app and try the steps in a Sandbox, then hands over a step-list Script. Claude
Code then runs the Script (Test run) and **independently reads the app's accessibility (UIA) tree** to
confirm that the result is really there. A Script counts as delivered only when it passed twice from a
fresh start and the check found the expected result.

This is done for one task in Eclipse and one in Excel. Excel is chosen because it is unlike Eclipse: a
ribbon instead of a Win32 menu bar, a grid instead of forms, Office instead of SWT. Whatever works only
on Eclipse shows up as a failure in Excel and is written down as a limit, in the app's notes and in
uiagent's limitations. uiagent is never changed just to fit one app.

Two side questions are closed with written evidence: what UFO² does better than uiagent (and how it
does it), and whether Power Automate Desktop is free and usable here.

Learning from a Demonstration (the user does the task by hand and uiagent records it) is the next
direction, not part of this spec. It is recorded in the roadmap so it isn't lost.

## User Stories

1. As an Author, I want to describe a task in plain words to the agent in a Script chat, so that I don't have to know selectors or step formats.
2. As an Author, I want the agent to propose the exact steps in plain language before it writes the Script, so that we agree on what will be automated.
3. As an Author, I want to correct the proposed steps in the chat (add a step, change a value, make a value a Parameter), so that the Script does what I mean.
4. As an Author, I want the agent to look at the running app through uiagent's MCP tools, so that its selectors come from the real UIA tree and not from guesses.
5. As an Author, I want the agent to try its steps in the playground Project (the Sandbox), so that testing never touches my real work.
6. As an Author, I want the agent to stop and ask for my Approval before any state-changing action outside the Sandbox, so that a test can't damage a real Project.
7. As an Author, I want the agent to hand over the Script as a step list that Studio saves as a new Revision, so that every attempt is kept and I can roll back.
8. As an Author, I want the delivered Script to run with no LLM call at all, so that it is fast, free and gives the same result every time.
9. As an Author, I want each step to check its own expected result (an `expect` or a postcondition), so that a run stops at the first step that went wrong instead of carrying on blindly.
10. As an Author, I want a failed Test run to go back to the same Script chat with what was expected and what was found, so that the agent can repair the Script.
11. As an Author, I want a repaired Script to need a passing Test run before it can be Published, so that a broken fix never reaches Operators.
12. As an Author, I want the Script's values that change between runs (project name, file names, column names, sort column) to be Parameters, so that one Script covers many cases.
13. As an Author, I want the Script to start the app or attach to it if it is already running, so that I can press Run without preparing anything.
14. As an Author, I want the Script to work while I use the PC for something else (no mouse, no keyboard, no focus stealing), so that automation doesn't block my work.
15. As an Author, I want to know when a step needed keyboard or mouse input instead of a UIA pattern, so that I know which Scripts need the PC left alone.
16. As an Author, I want everything the tests created (projects, files, workbooks) to be cleaned up afterwards, so that my apps stay as they were.
17. As an Author, I want an independent check of the result through the UIA tree after a run, so that "the Script said OK" and "the result is really there" are two separate facts.
18. As an Author, I want the Eclipse task to build a Java project with a given folder structure and files with given content, so that menus, wizards, trees, context menus and the text editor are all exercised.
19. As an Author, I want the Excel task to create a table with named columns and rows, then sort it by a column, so that the ribbon, the grid, a dialog and cell values are all exercised.
20. As an Author, I want the Excel task done through the UIA tree only, never through Excel's COM API, so that the result says something about apps like vFlash that have no COM API.
21. As an Author, I want every technique that worked on one app but not the other written down with the reason, so that I know what to expect on vFlash.
22. As an Author, I want each app's notes to list the selectors, workarounds and limits found, with the date verified, so that the next Script for that app starts from facts.
23. As an Author, I want the delivered Script to be runnable from the terminal too (its generated Python), so that I can schedule it or call it from other tools.
24. As an Author, I want both chat providers (Copilot and Claude) tried on at least one task, so that I know whether the corporate provider is good enough.
25. As an Author, I want a transcript of each authoring conversation kept (the Script chat on disk), so that I can see how many turns and how much back-and-forth a Script took.
26. As an Author, I want a short report per task: turns taken, Test runs until it passed, what failed and why, how long a run takes, so that I can judge whether the approach is practical.
27. As an Author, I want to know whether Claude Code reached the result only through the same Studio API a person uses, so that the proof holds for a real user and not just for an insider.
28. As an Operator, I want the Published Script to show up in the Run view with its Parameter form, so that I can run it without seeing chats or code.
29. As an Operator, I want a run to tell me in plain words which step failed and what was on screen instead, so that I can report it.
30. As the user, I want a written comparison of what UFO² does better than uiagent, with how UFO does it and whether uiagent should borrow it, so that my fear of "a common solution would be better" is answered with evidence.
31. As the user, I want to know whether uiagent's native-menu technique is Eclipse-specific or general, so that I can predict vFlash.
32. As the user, I want to know whether Power Automate Desktop is free here and whether an agent could author its flows without its designer, so that it is either tested or ruled out for a stated reason.
33. As the user, I want the Demonstration direction written in the project's roadmap with its order (after this spec), so that it is the next step and not forgotten.
34. As a future agent, I want the new headless Author client documented in uiagent's file map and Studio guide, so that I can rerun these end-to-end tests.

## Implementation Decisions

**Seams (one main seam, plus the existing one below it)**

- **Studio's HTTP API is the test seam.** Claude Code acts as the Author only through the routes the
  Studio page uses: create a Script chat for an app (optionally on its playground Project), send a
  message and read the event stream (text, tool calls, Approval requests, `script` / `script_error`),
  answer Approvals, start a Test run and read its step events, and Publish. Nothing private: no direct
  calls into Studio's modules, no editing of files on disk. If a route the Author needs is missing, it is
  added to the API (and used by the page too), not bypassed.
- **The UIA tree is the oracle.** The result check after a run reads the app's tree with uiagent's
  read-only CLI (snapshot/find) or the workspace's tree-printing helper, through the same Backend the
  Scripts use. On this PC the native UIA client is broken (ASSUMPTIONS A9), so both run on the .NET
  bridge Backend.
- No new seam inside Studio. The existing injectable provider and Backend seams stay as they are for unit
  tests.

**New: a headless Author client.** A small command-line client, standard library only (the
pywinauto-only rule holds), that wraps the Studio API for one person-like turn at a time: `new chat`,
`say "<text>"` (prints the agent's streamed answer, tool calls one line each, and any Script draft or
Approval request), `approve` / `deny`, `test-run` (prints the step events), `publish`, `show script`. It
keeps the current chat id between calls so Claude Code can hold a conversation turn by turn. It is the
only new module. It lives with Studio and gets a row in uiagent's file map.

**The conversation rule.** Claude Code says only what a person would say: the task, answers to the
agent's questions, corrections, "run it". It never pastes selectors or a ready Script. The agent does the
looking and writing with its MCP tools. That way the test measures the agent, not Claude Code.

**Tasks** (values may change during the chat, as with a real user):

- *Eclipse:* create a Java project `ScriptDemo` with source folder `src`, packages `app` and `app.util`,
  classes `app.Main` (prints a greeting) and `app.util.Text` (one static method), and a plain folder
  `docs` with a file `README.txt` holding one line. Parameters: project name, greeting text. The
  playground Project is a fresh copy of the template workspace (existing Eclipse Sandbox).
- *Excel:* in a new workbook, write a table with columns `Name`, `Department`, `Salary` and 6 rows, make
  it an Excel Table, sort it by `Salary` descending, save it as a given file. Parameters: file path, sort
  column, sort direction. The playground Project is a scratch folder for workbooks. Excel is registered
  as a workspace app (`apps/excel/app.json`).

**Done means, for each task:** the Script is a Published step list. It passed its Test run twice from a
fresh start (app closed, Sandbox reset). After each run, the oracle check confirmed the result:
- Eclipse: the project tree shows the folders, packages, classes and file, and the editor or file content
  holds the expected text.
- Excel: the header cells and the row order after sorting are as expected, and the saved file exists.

Everything the test made is removed afterwards.

**Generality check.** For every step technique used (UIA pattern, native Win32 menu, keyboard policy,
context menu, editor text, grid cell, ribbon), the report records whether it worked on Eclipse, on Excel
or both, and why. The Win32 menu technique reads the window's menu handle and posts the menu command. It
is expected to work on any app with a classic Win32 menu bar (Win32, MFC, WinForms, SWT), not just
Eclipse, and not on ribbon or WPF menus. Excel's ribbon tests the UIA path. Right-click context menus
have no verified headless path yet. The Eclipse task needs one (New > Folder in the project tree), so it
measures that limit.

**Where findings go.** App facts go to `workspace/documentation/<app>/notes.md`. Limits that hold for any
app go to uiagent's `docs/limitations.md`, and assumptions that changed go to `ASSUMPTIONS.md`. Each
task's report goes in this feature folder under `runs/`. The client goes in the Studio guide and the file
map. A fix to uiagent is allowed only when it is general: if it would help only one app, record a limit
instead.

**Provider.** Each task runs with the Copilot provider (the corporate target). The Eclipse task also runs
with Claude, to compare.

**Side question: UFO².** One research write-up in `ufo-eval/`: each thing UFO² does better than uiagent
(request decomposition, multi-app planning, the vision fallback for controls UIA misses, saving what
worked after a run, Office and app APIs through MCP, the evaluation agent, the safety guard). For each,
it records what uiagent's limit is, how UFO solves it (with the module), and whether to borrow it, with
a cost. It builds on the existing findings and code map rather than repeating them.

**Side question: Power Automate Desktop.** *Settled 2026-12-15: ruled out by the user (recorded in ASSUMPTIONS
A1). uiagent stays our own tool, borrowing ideas from UFO². The original question is kept below for context.*
Settle with primary sources:
- Is local, attended use free on Windows 11, and with which account?
- Can a flow be written as text by an agent and run from the command line, with no designer clicks?
- Would a corporate tenant block it?

If it is free **and** can be authored and run without its GUI, test it on the Eclipse task with scripts
only. Otherwise rule it out, with the reason, in uiagent's ASSUMPTIONS A1. Never with vFlash: no agent has
access to it.

## Testing Decisions

- A good test checks behaviour from outside: what the Author sees through the Studio API, and what the
  app's UIA tree shows afterwards. Not how Studio stores things internally.
- The headless Author client gets unit tests against Studio's HTTP API with the existing fake provider
  and fake Script app: a chat that yields a Script draft, an Approval round trip, a Test run with a
  failing step, Publish. Prior art: the Studio chat, Test-run/repair and approvals tests, which already
  drive the HTTP API with these fakes.
- The two app tasks are end-to-end runs on the real desktop, not unit tests. Their evidence is the
  report, the saved Script chat and the oracle check output. A cheap repeat check (run the Published
  Script, then the oracle) becomes an opt-in integration test per app, gated by an environment variable
  like the existing Eclipse ones. Prior art: the Eclipse integration tests.
- The full unit suite must still pass after any change to uiagent.

## Out of Scope

- **Demonstrations** (recording the user's own steps through UIA events and turning them into a Script
  draft). This is the next direction, after this spec is done. The proposal is in
  `ufo-eval/docs/ufo-overview.md`, and the order is in uiagent's roadmap.
- vFlash: no licence, so no agent ever tests on it. This spec only predicts it.
- Any use of an app's COM or scripting API (Excel's included) in place of UIA.
- New Studio page features or a new look. The page is not used in these tests.
- Exploration jobs, web research, Project Exploration, export/import, Parameter-file details. They stay
  as they are, and these tests don't change them unless one blocks the main path.
- Running UFO² again.

## Further Notes

- "Headless" here means two things: Claude Code uses no browser (Studio's API only), and uiagent acts
  through UIA patterns and window messages, without the physical mouse or keyboard, where it can. The
  apps themselves still run in the normal desktop session.
- Risks known going in: the Excel ribbon may need keyboard policy (limitations: ribbon menus go through
  UIA and may need it). Eclipse context menus have no headless path yet. The SWT "Create a Java project"
  link ignores UIA Invoke (ufo-eval findings).
- Roadmap order agreed on 2026-12-15:
  1. Agent-authored deterministic Scripts (this spec).
  2. Demonstrations.
  3. Agents that hold per-app knowledge (the App Model) in longer conversations.
