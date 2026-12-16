# Black-box tests on uiagent.exe, and one documented headless interface

**Status:** ready-for-agent

Comes from the grilling session of 2026-12-16. Tickets: [issues/](issues/), numbered in dependency order.
Baseline: the branch `headless-parity`, not `main` (ticket 01).

## Problem Statement

I want to ship two files: `uiagent.exe` and one Markdown manual. I can't tell whether that exe really does everything Studio
does, because most tests run the source code. The tests that can start the exe still import uiagent's own Python code, are
skipped unless a variable is set, and are not organised by what the user can do.

"Headless" is also used for different things in the docs: no mouse or keyboard, no Studio window, and apps on a hidden desktop.
Agents and I misunderstand each other because of it.

No person should be needed to test. That includes the chat in which a user and Studio's agent create a Script.

## Solution

- **Headless** gets one meaning: using uiagent through commands or another programmatic interface, not by clicking in Studio.
- The exe's commands are the documented interface to everything Studio does. Most of them exist already; this spec closes the
  gaps that testing and chatting through them show.
- A **black-box suite** gets only the exe and the manual. It is split by feature, so one feature can be tested alone.
- A second, read-only uiagent process (the **witness**) watches the app's accessibility tree while the first runs a Script, so a
  run is judged by what the app showed and not by the Script's own "passed".
- A very small number of tests let an LLM play the user: it reads the manual and talks to Studio's agent, message by message, in a
  conversation with an id, until a Script is published. That Script then runs with no LLM and the witness judges it.

## User Stories

Naming and documentation
1. As an agent, I want "headless" to mean one thing, so that I choose the right command.
2. As an agent, I want the manual to start with a table from task to section, so that I read only what I need.
3. As a developer, I want the docs to route from a short page to focused guides, so that an agent loads little context.
4. As a user with existing configuration, I want the old policy value `headless` to keep working, so that nothing breaks.

Reading the app
5. As a tester, I want the exe to print an app's whole accessibility tree as JSON, so that no other tool has to be installed.
6. As a tester, I want that output to be what Windows reports, with nothing shortened, merged or guessed, so that I can trust it.
7. As a tester, I want to watch the tree from a second process while a Script runs, so that I see each step's effect.
8. As a tester, I want the watcher never to change the app, so that it can't influence the result.
9. As a user, I want password values never printed, so that a test log can't leak them.

Running Scripts
10. As a tester, I want to run one Script on one app from the exe, so that I can check that single workflow.
11. As a tester, I want to know that the app was opened on the right Project, so that a pass on the wrong one is caught.
12. As a tester, I want each important step confirmed by the witness in the right order, so that a lucky end state is not enough.
13. As a tester, I want files the Script writes to be checked on disk, so that effects outside the tree count too.
14. As a tester, I want a deliberately broken Script to fail at the broken step, so that I know the tests can fail.
15. As an Operator, I want saved Parameter files, revisions and published Scripts covered, so that what I run is what was published.
16. As a user, I want tests to run in the background, so that I can keep using the PC.

Agents and MCP
17. As an agent, I want each MCP tool to work from the exe, so that I can find, click, type and read.
18. As an agent, I want the same tools as single commands with sessions, so that I can work without an MCP client.
19. As a tester, I want two sessions on two apps at once, so that I know they don't mix.

Exploration and the App Model
20. As a tester, I want to run an Exploration without an LLM and read the App Model it made, so that this feature is tested alone.
21. As an agent, I want to be told when an app has no App Model, with the flags that answer, so that I never wait for a person.
22. As a tester, I want App Model export and import checked between two clean data folders, so that models can be shared.

Conversations
23. As an agent playing the user, I want to list all open conversations with their ids, so that I can pick one up again.
24. As an agent playing the user, I want to send a message to a conversation id and get the answer from the same command.
25. As an agent playing the user, I want to pass long messages by file or stdin, so that the shell's quoting can't damage them.
26. As an agent whose shell stops long commands, I want to send a message without waiting and collect the answer later.
27. As an agent playing the user, I want to see and answer Approval requests by conversation id.
28. As an agent playing the user, I want the answer as one JSON object with the text, the Script draft and open Approvals.
29. As a tester, I want two conversations used in turn to keep their own history, so that ids are known to work.
30. As a user, I want Studio's agent to try the steps on the app before it writes the Script, so that the Script fits the app.
31. As a user, I want to describe a workflow in my own words and get a Script that runs without an LLM.

Running the suite
32. As a developer, I want to run one feature's tests by name, so that I get an answer quickly.
33. As a developer, I want the LLM tests separate, so that the normal run costs nothing and gives the same result each time.
34. As a developer, I want the suite to fail when the exe is missing or old, so that I never test the wrong build.
35. As a developer, I want my own Notepad++ session and Eclipse workspaces untouched by tests.
36. As a developer, I want a failure to keep the run log, the watched tree and the conversation, so that I can find the cause.
37. As a developer, I want to be told which manual command has no black-box test, so that coverage can't quietly shrink.
38. As a developer, I want a release to require a passed suite on that exact exe.

## Implementation Decisions

**Interface**
- **The command line is the public interface.** Studio's HTTP API stays internal: the page and the commands both use it, and a
  parity test already proves that each route the page calls has a command. Commands need no port, no server started by hand and no
  HTTP client, and any agent with a shell can use them. MCP is the second public interface, for agents that drive an app.
- The existing contract stays: `--json` gives one object; exit 0 done, 1 failed, 2 a question that names the flag answering it.
- **Nothing fails silently and nothing waits for a person.** An app without an App Model gives exit 2 with the two flags `--explore` and
  `--no-explore`. A caller who wants no question passes `--no-explore` from the start.

**Names**
- *Headless*: as above. *Background run*: apps on a hidden desktop, `--background`. *Input policy*: what an action may use.
- The lowest input policy becomes `no-input`. `headless` stays accepted everywhere a policy is read (tools, variables, saved
  files) and is never printed as the current policy.
- The guide that describes test runs and logs no longer owns the word. A short "headless" page says what it means and routes to the
  guides on commands, sessions, Background runs, conversations, MCP and run logs.

**The tree**
- A new read-only command prints every element of an app's windows: role, name, AutomationId, class, value, states,
  supported patterns, rectangle, window handle, process id and children, in UIA's own order.
- It reads through the existing capture code and leaves out everything added for readability: no shortening, no merged
  wrapper panes, no guessed labels, no limit on nodes, off-screen elements included and marked as UIA marks them.
- The one exception is a password field: its value is left out, and the element says so.
- `--watch` keeps one process running and prints a line with a time and the new tree whenever the tree changes. This is needed
  because each start of the one-file exe takes seconds, so repeated single calls would miss steps.
- `snapshot` stays as it is: short, for an LLM to read.

**Conversations**
- The existing `chat` commands stay the way to do it: `chat new` prints an id, `chat say APP CHAT TEXT` streams the answer to the terminal and
  ends with the turn, `chat show` prints the history.
- Added: all apps' conversations in one list; a message from a file or stdin; sending without waiting plus a command that waits for
  and prints the answer; listing, approving and denying Approvals by conversation id (today only through `author`, which remembers
  one current chat).
- The JSON answer says how the turn ended: answered, waiting for an Approval, or failed.

**The suite**
- It is part of the repo and runs with pytest at home. It never imports uiagent, and a test enforces that.
- Each test gets a new folder with a copy of the exe and the manual, its own data, log and map folders, its own port and its own hidden
  desktop. Python and the repo are not reachable from the processes it starts.
- It runs on the hidden desktop by default, with separate settings for Notepad++ and a new workspace for Eclipse.
- A missing or old exe fails the run. A missing Notepad++ or Eclipse skips its tests and says so; a release run counts that as a failure.

## Testing Decisions

- **One seam: the exe as a process.** Commands, stdin/stdout, exit codes, MCP over stdio, and the files it documents. This was
  agreed in the session. Nothing inside uiagent is called or faked.
- A good test starts from what the manual promises and checks what the app showed. It never checks internals or an LLM's wording.
- **Who decides:** asserts on the witness's tree and on files. An LLM never decides a pass.
- **The witness shares its tree reader with what it checks**, so a bug in that reader could hide in both. Accepted: no separate
  comparison with plain pywinauto. Three things limit it: files on disk are checked where there are any, the new command has unit tests that
  its output matches the captured elements one to one, and each group has a test that must fail.
- **Watching can miss a state that lasts less than one read** (about half a second on Eclipse). Tests assert only states that last,
  in order, and never that nothing happened between them.
- Groups: reading, Scripts, MCP and sessions, Exploration and App Model, conversations (no LLM), Studio's other commands, LLM.
  The small WinForms demo app covers most cases quickly; Notepad++ and Eclipse cover real workflows.
- **LLM group, three tests at most:** (1) fixed messages create a Script for Notepad++; (2) an LLM with only the manual and a goal plays
  the user for Notepad++; (3) the same for Eclipse. Two tries each, and the report says when the second was needed. At home both
  sides are Claude; the user's side and Studio's provider can each be set to Copilot.
- Prior art: the background, call, operator, MCP and agent-made-Script integration tests (they can already start the exe), the
  acceptance test's empty environment and prompt, ticket 09's separate observer, the manual test that compares commands with the manual.
- The source suites stay. A bug found by a black-box test also gets a unit test.

## Out of Scope

- An LLM that judges the app after a run. It may come later as a note in the report that never decides.
- A fidelity test against plain pywinauto, and shipping pywinauto or Python to the PC under test.
- A public HTTP API.
- A `selftest` command inside the exe, and running the *pytest* suite on the work PC (it needs Python). The work PC gets the
  release tests instead, see the amendment below.
- Tests on vFlash or Excel.
- Recording the user's actions (Demonstrations).

## Further Notes

- **State on 2026-12-16.** All ten headless-parity tickets are built, on the branch `headless-parity`, 91 commits ahead of `main`; only the
  last acceptance run is incomplete (its Eclipse half on the newest build). `main` has none of it, and the copies of those tickets in the main
  checkout still say `ready-for-agent`.
- **`main` has uncommitted work that the branch lacks**: changes in 19 files (Script runner, selectors, session and others), three unit test files
  and a Notepad app with its Script. The changes don't apply cleanly to the branch. An exe built from the branch misses them.
- Ticket 10 of headless-parity found that Script checks with unknown keys passed without checking. That is why each group needs a test that
  must fail.
- Focus and cursor can only be watched in an unlocked session.

## Amendment of 2026-12-16: the release carries its own tests

Asked for by the user when the implementation started. It replaces the earlier decision that nothing is tested on the work PC.

- A release holds everything the work PC needs: `uiagent.exe`, `AGENT_MANUAL.md` (the man page: purpose, every command, the MCP
  tools, exit codes), and `uiagent-tests.zip` (the **release tests**), plus the checksums of all of them.
- The release tests are a **deterministic PowerShell script** with a **short Markdown guide for the agent** that runs it. The script
  decides pass or fail; the agent starts it, reads the report and sends it back. No person tests anything, and no LLM judges.
- They are black box and headless: they use only the exe's commands and MCP server. They need no Python, no repo, no module to
  install and no admin rights, and run on Windows PowerShell 5.1 and PowerShell 7.
- They cover the programs installed on both PCs: Notepad++ or Windows Notepad, and Eclipse. A missing program is reported as
  skipped, never as passed, and a run in which no app could be tested fails.
- They use the witness: what the app showed and the files on disk decide, not the Script's own "passed".
- The same zip runs at home, against the exact exe to be published, before anything is published.

39. As a user, I want to download the exe, the manual and the tests from one release, so that the work PC needs nothing else.
40. As an agent on the work PC, I want one command that tests the exe on the apps installed there and one report to send back, so that no
    person has to check anything.

Ticket: [12](issues/12-release-tests-for-the-work-pc.md).

## Amendment of 2026-12-16 (afternoon): Studio exe, Copilot inside, the manual

Asked for by the user during the implementation.

- **Two exes per release.** `uiagent.exe` is the headless one: every command, the MCP server, what the work PC downloads and what the
  release tests test. `uiagent-studio.exe` is the same code as a window without a console, for a person at home. The work PC doesn't
  download it.
- **Copilot CLI comes with uiagent.** A new PC needs no separate install. Whether it is embedded in the exe or downloaded from GitHub on
  first use is decided by research on GitHub's terms (ticket 14). The user's own Copilot install and config are never changed.
- **Connecting to Copilot.** One command and one Studio screen connect a personal GitHub.com account or a company's GitHub Enterprise
  (host given), by device flow or a token. An agent can run it and tell the person the code; no test signs a real account in.
- **The manual is complete.** `AGENT_MANUAL.md` names every command, option and MCP tool of the shipped exe, and a test enforces it.
- **Documentation by progressive disclosure** (root `AGENTS.md` → `uiagent/AGENTS.md` → focused guide → code), for this spec's work,
  including what tickets 01 and 02 changed.

41. As a user, I want the GUI in the release too, without the work PC having to download it.
42. As a user on a new PC, I want Copilot to work without installing it myself.
43. As a user, I want to connect my personal or my company's Copilot account with one command or one screen.
44. As an agent on the work PC, I want every function of the exe in the manual, so that I never need anything else.

Tickets: [13](issues/13-studio-exe-in-the-release.md), [14](issues/14-research-bundling-copilot-cli.md), [15](issues/15-bundled-copilot-cli.md),
[16](issues/16-connect-to-copilot.md), [17](issues/17-manual-covers-every-headless-function.md).

### Dependency graph (updated)

| Ticket | Blocked by |
|---|---|
| 01, 02 | done |
| 03 tree | 01 |
| 04 suite | 03 |
| 05, 06, 07 | 04 |
| 08 conversations | none (its black-box tests move to 09) |
| 09 rest of Studio | 05, 06, 07, 08 |
| 10 LLM plays the user | 05, 08 |
| 12 release tests | 03 |
| 13 Studio exe, 14 Copilot research, 17 manual | none |
| 15 Copilot inside | 14 |
| 16 connect to Copilot | 15 |
| 18 jobs never take the user's app (found by 07) | none |
| 11 release | 02, 09, 10, 12, 13, 16, 17, 18 |


## Amendment of 2026-12-16 (evening): the HTTP API becomes the public interface

The user reversed "The command line is the public interface". Re-planned in [../http-api/spec.md](../http-api/spec.md):
tickets 09, 10 and 11 here are replaced there; 02, 04, 12, 13 and 17 are reworked there.
