# Round 5

**Build:** `uiagent 84176fd Merge the review fix round (exe, built 2026-12-16 05:26 UTC)`

**Notepad++**
- **Task 1, find, register, separate data, playground: DONE.** `app find "Notepad++"` printed `C:\Program Files\Notepad++\notepad++.exe (Start menu)`, and `app add "Notepad++"` printed `added notepad`. Before the first start I wrote `profile.json` (`-multiInst -nosession -settingsDir=…\round5\npp-settings`, update check off). `project import notepad …\npp-playground --playground` printed `(playground)`.
- **Task 2, attach, read, act, check from the command line: DONE.** After `call ui_start --app notepad --new-instance --no-explore --background` (pid 23764), I ran `call ui_snapshot`, `call ui_act --action menu --value "File > New"` and `call ui_act --action type … "acceptance round five line"`. `call ui_verify --args "@npp-checks.json"` printed `ok: [e5] pane "acceptance round five line" [class="Scintilla"]`.
- **Task 3, Script made by a Claude chat: DONE.** `chat new notepad … --provider claude --model sonnet --background --no-explore`, then `chat say` printed `Script draft saved: type-text-in-a-new-tab-and-discard-it revision 1`, with Parameter `text`.
- **Task 4, test-run, publish, Operator run: DONE.** From a closed app, `script test-run … --param "text=my own test value 42" --background --confirm` printed `PASSED in 19.0 s (run 20261216-075847-087)`. The first attempt without `--confirm` exited 2 for the intended "answer No" step. `script publish` printed `published revision 1`, and `operator run … --param "text=operator value 77" --background --confirm` printed `PASSED in 19.0 s (run 20261216-075925-523)`.
- **Task 5, MCP tools: DONE.** `ui_start(notepad, new_instance=true)` started pid 8216. After `ui_snapshot` and `ui_act(menu "File > New")`, `ui_verify` printed `ok: [e72] tabitem "new 2" {selected}` and `tabitem: 2 matches (want 2)`.

**Eclipse**
- **Task 1, find, register, separate data, playground: DONE.** `app find eclipse` printed `%USERPROFILE%\tools\eclipse\eclipse.exe (on disk)`, and `app add Eclipse --exe …` printed `added eclipse`. Before the first start I wrote `profile.json` (`-data …\round5\eclipse-ws`). `project import … --playground --follow` printed `(playground)`.
- **Task 2, attach, read, act, check from the command line: DONE.** After `call ui_start --app eclipse --new-instance --no-explore --background --session ecl` and `call ui_snapshot`, `ui_act` opened `window "New Project"` and `ui_act click` pressed Cancel. `call ui_verify --args "@ecl-checks.json"` printed `ok: window "New Project" gone`.
- **Task 3, Script made by a Claude chat: DONE.** `chat say eclipse e39712c7410b "…"` printed `Script draft saved: create-a-general-project revision 1`, with Parameter `name`.
- **Task 4, test-run, publish, Operator run: DONE.** From a closed app, `script test-run … --param name=MyOwnProbe --background --new-instance` printed `PASSED in 59.7 s (run 20261216-080511-661)`. `script publish` printed `published revision 1`, and `operator run … --param name=OperatorProject --background --new-instance` printed `PASSED in 58.6 s (run 20261216-080638-915)`.
- **Task 5, MCP tools: DONE.** `ui_start(eclipse, new_instance=true)` started pid 21568. After `ui_snapshot` and `ui_act(select, "OperatorProject")`, `ui_verify` printed `ok: [e29] treeitem "OperatorProject" {collapsed, selected}`.

**Cleanup: DONE.** Every app was closed with `background close` and both `call` sessions were detached. `engine stop` printed `stopped`. Then `engine status` printed `not running`, `background list` printed `nothing is running in the background`, and `session list` printed `no sessions`. The MCP server itself belongs to my client and ends with it. The playground workspace keeps the projects made by the runs and the two the chat made while trying (`uiagent_trial_1`, `uiagent_trial_2`).

**STUCK**

Nothing blocked a task. These are the places where the manual and the program differed, or where I had to read past something:

1. **`project import --follow` exits 0 when the reading fails.**
   - Manual section: COMMAND REFERENCE > `project` ("Exit 1 with --follow: the reading failed").
   - Expected: exit 1.
   - Happened: `project import eclipse …\eclipse-ws --playground --follow` printed `Reading eclipse-ws: Eclipse is not running; open eclipse-ws in it and explore the Project again` and exited 0. Right after, `project explore eclipse eclipse-ws --follow` failed with the same message and exited 1.
   - Would help: the same exit code from both, or a line in the manual saying that `import --follow` exits 0 once the import itself worked.
2. **`--new-instance` did not start a second instance when uiagent's own instance was already open in the background.**
   - Manual sections: BACKGROUND ("`--new-instance` starts a second one in the background") and COMMAND REFERENCE > `operator`.
   - Expected: a new Eclipse process, or a message that the running one was used because of X.
   - Happened: the test-run had left pid 13404 open. `operator run eclipse … --background --new-instance` ran in that same pid 13404, printed no `Started Eclipse`, and did not mention the flag.
   - Would help: state that `--new-instance` means "separate from the user's instance" and reuses one uiagent already started.
3. **A failed follow prints its last line twice.**
   - Manual section: COMMAND REFERENCE > `explore` / `project`.
   - Expected: the error once.
   - Happened: both `explore follow notepad j1797400578-1` and `project explore eclipse eclipse-ws --follow` printed the `… is not running; open … in it and explore the Project again` line twice in a row. `project import --follow` printed it once.
4. **`app add` stores an unescaped window regex.**
   - Manual sections: SYNOPSIS (`--window` is a regular expression) and COMMAND REFERENCE > `app` (the example escapes it as `Notepad\+\+`).
   - Expected: an auto-detected pattern that is escaped.
   - Happened: after `app add "Notepad++"`, `app list --json` showed `"window": "Notepad++"`. As a regex that does not mean the literal name and could also match Windows Notepad's title. It caused no failure in this run.
   - Would help: escape the name when deriving the pattern.

ACCEPTANCE: PASSED
