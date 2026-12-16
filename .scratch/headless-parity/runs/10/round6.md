# Round 6

Build: `uiagent 2c9f681 Merge the self-contained manual (exe, built 2026-12-16 06:41 UTC)`

**Notepad++**
- **Task 1, DONE.** `app find "Notepad++"` printed `C:\Program Files\Notepad++\notepad++.exe`, `app add notepad ...` printed `added notepad`, and `project import notepad ...\npp-play --playground` printed `imported npp-play ... (playground)`. Its `profile.json` uses `-multiInst -nosession -settingsDir=...\round6\npp-settings`, with `noUpdate` set to yes.
- **Task 2, DONE.** `call ui_act --action menu --value "File > New"`, then `call ui_act --action type --target e5 --value "hello from round six"`. `call ui_verify --args "@check-npp.json"` printed `ok: [e5] pane "hello from round six"` and `ok: [e72] tabitem "new 2" {selected}`.
- **Task 3, DONE.** `chat new notepad ... --provider claude --model sonnet` and `chat say` produced `type-text-in-a-new-tab-and-discard-it`, with Parameter `text`. Revisions 1 and 2 failed their test runs; the same chat produced revision 3, which works (see STUCK 1).
- **Task 4, DONE.** From a closed app, `script test-run ... --param "text=my own test value" --background --new-instance --confirm` printed `Started notepad` and `PASSED in 22.3 s (run 20261216-085026-024)`. `script publish` printed `published revision 3`. `operator run ... --param "text=an operator's other value" ...` printed `PASSED in 22.8 s (run 20261216-085109-066)`.
- **Task 5, DONE.** I did the steps with `call`, then ran `script save notepad npp-replace.json`. The test run printed `PASSED in 27.1 s (run 20261216-085307-288)`, and publish printed `published revision 1`. `operator run` with `one cat`/`cat`/`dog`/`one dog` printed `PASSED in 27.0 s (run 20261216-085356-139)`.
  - **Deliberate failure:** `operator run ... --param "result=red plane, blue plane"` printed `FAIL 9. Check that the tab holds red plane, blue plane`. The two lines under it said what was wrong: `expected: pane[class="Scintilla"] exists with name 'red plane, blue plane'` and `found: its name is 'red bus, blue bus'`. It ended with `FAILED at step 9 (run 20261216-085442-062)`.
- **Task 6, DONE.** MCP `ui_start(notepad, new_instance)` returned `"started": true`, `ui_snapshot` read the tree, `ui_act` fired `File > New`, and `ui_verify` returned ok for `tabitem "new 2" {selected}` and `window "new 2 - Notepad++"`.

**Eclipse**
- **Task 1, DONE.** `app find eclipse` printed `%USERPROFILE%\tools\eclipse\eclipse.exe`, `app add eclipse ...` printed `added eclipse`, and `project import eclipse ...\eclipse-ws --playground` printed `imported eclipse-ws ... (playground)`. It was only started with `-data` on that new workspace.
- **Task 2, DONE.** `call ui_act --action menu --value "File > New > Project..."` printed `+ window "New Project"`. I clicked Cancel, and `call ui_verify --args "@check-ecl.json"` printed `ok: window "New Project" gone`.
- **Task 3, DONE.** `chat new eclipse ... --provider claude --model sonnet` and `chat say` produced `create-a-general-project` revision 1, with Parameter `name` and a postcondition on the Project Explorer.
- **Task 4, DONE.** From a closed app, `script test-run ... --param name=RoundSixTest --background --new-instance` printed `Started eclipse` and `PASSED in 51.8 s (run 20261216-085953-015)`. Publish printed `published revision 1`. `operator run ... --param name=OperatorProject` printed `PASSED in 54.8 s (run 20261216-090115-766)`. Both `.project` files are on disk.
- **Task 5, DONE.** I did the steps with `call`, then ran `script save eclipse eclipse-file.json`. `test-run --param name=testrun.txt` printed `PASSED in 30.5 s (run 20261216-090420-539)`, publish printed `published revision 1`, and `operator run --param name=operator-file.txt` printed `PASSED in 30.2 s (run 20261216-090521-965)`. Both files are on disk in `eclipse-ws\OperatorProject\`.
- **Task 6, DONE.** MCP `ui_start(eclipse, new_instance)` returned `"started": true`, `ui_snapshot` read the tree, `ui_act` expanded `OperatorProject`, and `ui_verify` returned ok for `expanded` and for `treeitem "operator-file.txt"`.

**Clean-up:** `session list` printed `no sessions`, `engine stop` printed `stopped`, `engine status` printed `not running`, `background list` printed `nothing is running in the background`, and `windows --background` printed nothing. I could not list processes, so I did not check for the MCP server process, which belongs to my client.

**STUCK**
1. **A `value` check gives different answers in `call ui_verify` and in a Script run** (SCRIPTS, "A check"; CALL).
   - Expected: the same check on the same control to give the same result in both.
   - Happened: test runs `20261216-084509-368` and `20261216-084748-671` failed with `expected: pane[class="Scintilla"] exists with value 'my own test value'` / `found: its value is ''`, although the text had arrived. On that same app, still open, `call ui_verify` with the same target and `value` printed `ok: [e5] pane "my own test value"`.
   - Effect: the chat's agent tried its `value` checks live, saw them pass and saved them. After `chat say ""` it diagnosed a timing problem and saved another failing revision. Only after I told it to check `name` did the Script pass.
   - What would help: one implementation for both. Failing that, a warning in "A check" that `value` on such a pane is empty in a Script run, and a hint in the failure when the name equals the expected value.
2. **An app was running again after a chat turn that called no tools** (THE WHOLE FLOW; `profile.json`).
   - Expected: after `background close --force` (which closed pid 3580) and a 9.8 s `chat say` with no tool calls, the next `test-run` would start from a closed app.
   - Happened: that test run printed no `Started notepad` and passed on an instance that was already open, so it looked like the proof task 4 asks for and wasn't. I closed the app, confirmed with `background list`, and ran it again. Similarly, in the first chat turn the agent reported that its `ui_start` attached to an instance already running, though I had closed mine before `chat new`.
   - The manual says chats on the playground start a closed app, but not that this can happen without any tool call.
   - What would help: print `Started ...` / `still running ...` for `chat say`, and `Attached to the running ...` for `test-run`.
3. **`ui_batch` raised a raw Python exception on an `expect` step** (COMMAND REFERENCE, `call ui_batch`).
   - I wrote `{"do": "expect", "target": ..., "expect": [{...}]}`, going by the step format given there.
   - It printed `KeyError: 'checks'`, after the three earlier steps had already changed the app. `{"do": "expect", "checks": [...]}` worked.
   - What would help: document the shape of an `expect` step in a batch, validate all steps before running any, and name the missing key in a sentence.
4. **The quoting rules for selectors on a PowerShell command line are incomplete** (CALL; COMMAND REFERENCE, `describe` and `snapshot`).
   - `describe "pane[class=\"Scintilla\"]" --process ...` failed with `unrecognized arguments: Scintilla\]`.
   - `snapshot --root 'tab[name=Project Explorer]'` failed with `bad attribute at 3`, while `--target 'pane[class=Scintilla]'` had worked unquoted.
   - I switched to JSON files for `call`. The reading commands have no `--args "@FILE"`. A working PowerShell example with a quoted name containing a space, plus the rule for when quotes are required, would help.
5. **The usage line for a wrong invocation leaves out most commands.** The error from STUCK 4 printed `{mcp,windows,snapshot,find,menu,describe,run,run-script,run-py,test,report,mcp-config,background,author,studio}`, with no `call`, `session`, `app`, `engine`, `script`, `chat` or `operator`. That reads as if this exe doesn't have them.
6. **The chat's Scripts contain things that weren't asked for or documented** (SCRIPTS, "A Parameter").
   - Both have a required `project_path` / Workspace folder Parameter, with an absolute path from this PC as its default, that no step uses. I had asked for one Parameter.
   - They also use keys the manual doesn't list (`scope`, and `screen`, `target`, `group` on Parameters), although the manual says unknown check keys are refused and says nothing about these.
7. **Some generated step titles are hard to read** (SCRIPTS, `postcondition`). A count check on `tabitem[name*="new "]` printed as `Check that new  has count 1`, and the empty-editor check as `Check that Scintilla has name ''`. Neither says "one tab is left" or "the editor is empty". A `say` on postcondition checks, if it exists, should be documented.

ACCEPTANCE: PASSED
