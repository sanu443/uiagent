# Assumption ledger

What this project is betting on. Updated whenever evidence changes.

## A1: We build on an existing, popular open-source base rather than from scratch
- Status: holding (decided 2026-12-09 by Mihai: "base your work on existing projects")
- Choice: pywinauto (6.5k stars, BSD-3, Python, `pip --user`, no admin). uiagent adds only the agent layer.
- Evidence (GitHub API and code reading, 2026-12-09):
  - vercel-labs/agent-desktop, 28.6k stars, Apache-2.0: UIA CLI without input, with MCP. It refuses to open Eclipse's menu bar without input (POLICY_DENIED), its refs last one snapshot, and its output is ~21 KB of JSON for Eclipse. It's written in Rust.
  - CursorTouch/Windows-MCP, 12.7k stars, MIT: Click/Type resolve labels to screen coordinates and move the real mouse. PostHog telemetry is on by default. It needs Python 3.14+ and pulls in dxcam/pillow/fastmcp.
  - microsoft/UFO, 10.3k stars: full agent that needs its own LLM endpoint.
  - pywinauto already implements Win32 menus without input (WM_INITMENUPOPUP + WM_COMMAND), UIA pattern actions, ComboBox selection and keyboard input.
- Implication if broken: the agent layer (snapshot, refs, selectors, recipes, MCP) is ~1.5k lines and only touches pywinauto through wrappers, so it could be moved onto another base.
- Power Automate Desktop: ruled out by Mihai on 2026-12-15 ("not gonna be the right solution for us"). It is installed on this PC (Store package `Microsoft.PowerAutomateDesktop`) but was not tested. uiagent stays our own tool; ideas may be borrowed from Microsoft UFO² (`../ufo-eval/`).
- Last checked: 2026-12-15

## A2: UIA patterns can drive every control without input
- Status: broken, mitigated
- Evidence: Eclipse's native menu bar ignores ExpandCollapse.Expand and blocks on Invoke without showing a menu. agent-desktop refuses the same action. Reading the HMENU (pywinauto Menu) and *posting* WM_COMMAND opened File > New > Java Project and Help > About without Eclipse taking the foreground.
- Implication: classic menus go through the native channel (`menu` action). Owner-drawn or ribbon menus still need UIA elements or keyboard policy.
- Right-click menus (2026-12-15, `context_menu`, ticket 03 of agent-authored-scripts): UIA has no pattern that opens one, but window messages do. Eclipse: `WM_CONTEXTMENU` to the Package Explorer tree opened the project's popup (`#32768`) with no foreground change; its HMENU listed the dynamic New submenu, and `WM_COMMAND` after Escape opened New > Folder (a Script step then created `docs`). Excel: its grid ignores `WM_CONTEXTMENU`, but the Apps key posted to the grid opened the cell menu in the UIA tree, and Invoke on "Insert..." opened the Insert dialog. Both without input; a control that reacts to neither message needs `keyboard` policy.
- Excel (Microsoft 365, 2026-12-15, native client, input policy `no-input`, ticket 02 of agent-authored-scripts): the start screen's "Blank workbook" opened by Invoke, ribbon tabs switched by `select`, ribbon buttons, cells (`dataitem#A1`) and the Create Table dialog work through UIA. **A pattern call can succeed and do nothing**: ValuePattern `SetValue` on a cell shows the text in the UIA tree but the workbook never gets it (a formula stays text, Create Table finds an empty range, the cells are blank after any redraw); the Save As dialog's file name box takes `SetValue` (WM_SETTEXT) and still saves under the old name; selecting an item of the Sort dialog's combobox through SelectionItem changes the display, not the dialog ("All sort criteria must have a column specified"). What works without input is what a person's keyboard does, posted as window messages: `WM_CHAR` to the control's window (a cell after selecting it, the file name box), `WM_KEYDOWN` Enter/Tab/F12 (the `type` / `keys` actions under `no-input`, `uiagent/keymsg.py`). A Script must therefore check values with `expect` (read back), and a check by the tree after an action that "worked" is not proof on such apps (the oracle checked the sort order and the saved file).
- Windows 11 Notepad (WinUI 3, 2026-12-16, `no-input`): the menu bar's `MenuBarItem` opens by UIA Expand with no focus, but the call returns only after about 2 s, so uiagent now waits up to 3 s more for a call still running (`actions.open_submenu`) and Script steps take the same drawn-menu path as `ui_act` (`PywinautoBackend.act`). The flyout's items appear under a `PopupHost` pane and Invoke works. The editor (`document "Text editor"`, RichEdit) takes ValuePattern writes, but for about 0.5 s after "Add New Tab" the tree still shows the old tab's editor, and a write then is lost; the Runner reads a written field back and writes again while it is empty (`Runner._rewrite_if_lost`). The editor reads line breaks back as `\r`.
- Last checked: 2026-12-16

## A3: UIA runtime ids identify an element across snapshots
- Status: shaky, mitigated
- Evidence: MSAA-proxied toolbar buttons share one runtime id, and SWT split buttons get a new id on every query. With the RefRegistry fallback (parent ref, role, name, id, nth), 128/128 uniquely-pathed Eclipse elements kept their ref across snapshots (test_refs_survive_snapshots).
- Last checked: 2026-12-09

## A4: A whole Eclipse window can be snapshotted fast enough for an agent loop
- Status: holding
- Evidence: one CacheRequest, ~170-300 nodes with 36 properties each in 0.4-0.7 s. For comparison, pywinauto's descendants() took 1.5 s for the same window reading only 4 properties. On 2026-12-16 (`tests/integration/measure_reads.py`, hidden desktop): Eclipse on a new workspace 141 elements in 0.34-0.65 s, Notepad++ 71 in 0.11-0.17 s; a WinForms window with 5,000 rows 3.4-5.7 s, the app walking its elements being the cost (about 1 ms each). Where it is too slow, a step reads less: `ui_act` with `changes: false` (and a ref read alone), waits on refs, and Script steps that read only the window they name on apps of 1,000 elements or more (docs/limitations.md, "Speed and turns"). UIA change events were no way to read less: Notepad++ and Eclipse raised none on the hidden desktop.
- Last checked: 2026-12-16

## A5: The agent never needs coordinates or screenshots
- Status: holding for the tested flows
- Evidence: the WinForms demo and Eclipse (create and delete project, wizard, dialogs, menus) run under input policy `no-input`. The tests assert that the mouse never moved and that no step used input. Since 2026-12-09 also: writing code into the Eclipse Java editor (its ValuePattern), saving, Run As > Java Application and reading the Console (test_create_project_add_class_and_run_it_without_input). Not yet tested: editors that expose no Value or Text pattern, drag and drop.
- Last checked: 2026-12-09

## A6: Actions without input keep working with the session locked (overnight runs)
- Status: confirmed on the hidden desktop (`--background`), untested on the user's own
- Why we believe it: pattern calls and posted window messages do not depend on the input desktop. On 2026-12-16 four Scripts and their Claude chats ran on Notepad++ and Eclipse while the session was locked (`.scratch/headless-parity/runs/09-agent-made-scripts.md`).
- Last checked: 2026-12-16

## A7: A window's title identifies a screen across runs (GUI map key)
- Status: shaky
- Why we believe it: Eclipse's main window has a stable UIA name ("Eclipse SDK"), and most dialogs have fixed captions.
- Evidence: holds for the demo app and the Eclipse dialogs tested. Dialogs whose title holds data ("Properties for X", file names) break it: every title becomes its own screen (docs/limitations.md M1).
- Implication if broken: `ui_goto` can't find those screens and the map grows. The fix would be to key screens by window class plus control layout instead of the title.
- Last checked: 2026-12-11

## A8: Menu items ending in "..." only open a dialog, and Cancel undoes it (safe auto-exploration)
- Status: untested beyond the demo app
- Why we believe it: Windows UX convention; destructive words are filtered by `Session.DENY`.
- Evidence: test_explore_maps_menus_and_dialogs_without_side_effects (demo app). Not run on Eclipse with `dialogs=true`; the filter is English-only.
- Implication if broken: `ui_explore dialogs=true` could change app state. Keep `include=` narrow on real apps.
- Last checked: 2026-12-11

## A9: The native UIA COM client (IUIAutomation via comtypes/pywinauto) works on this PC
- Status: broken (found 2026-12-11)
- Evidence: after the reboot of 2026-12-11 05:25 (updates KB5137299, KB5135566, KB5135565 installed 2026-12-09), `IUIAutomation.GetRootElement().FindAll(children)` returns 0 elements, in STA and MTA, from the agent shell and from an Explorer-launched process. `ElementFromHandle` works but sees only the window itself (Notepad: 1 descendant). Win32 `EnumWindows` sees 219 windows. The managed client (`System.Windows.Automation` from PowerShell) still sees 6 top-level windows and 13 Notepad descendants. Integration tests passed on 2026-12-09, before the reboot.
- Implication if broken: every snapshot is empty, so nothing in uiagent works on this PC, and the exploration prototype can't run.
- Workaround in Exploration (2026-12-11): `uiagent.explore.bridge.BridgeBackend` reads the tree through the managed client (`uiagent/explore/uia_bridge/bridge.cs`, built by the .NET Framework's csc.exe on first use; no Python package). Select it with `UIAGENT_BACKEND=bridge`. The Survey of Eclipse ran end to end through it (A14).
- Update 2026-12-11 ~09:25: not reproducing. `py -m uiagent snapshot --process eclipse.exe` returned Eclipse's full tree, `find` matched controls, and a Flow attached and fired `File > New > Java Project` through the pywinauto backend. Cause of the earlier failure unknown; keep the .NET bridge plan until it holds across a reboot.
- Update 2026-12-14: broken again for top-level listing (`Desktop(backend="uia").windows()` and `py -m uiagent windows` return nothing; the handshake unit test fails on it), while a pid-scoped tree works (Notepad read in full through `PywinautoBackend`). Windows Settings' page and Edge's page content stay empty through every client, managed one included (limitations.md B6).
- Update 2026-12-15: working again from the agent shell: `py -m uiagent windows` lists top-level windows (Notepad, Eclipse, Excel), and `snapshot --process` read Notepad's and Excel's full trees through the native client. The unit suite passed 269/269 (handshake test deselected, not re-run).
- Update 2026-12-15 (later): the workaround is gone on this PC: the antivirus (Bitdefender) deleted `uia_bridge/bridge.exe` and blocks writing that file name again, so the bridge can't be built until the user adds an exclusion. All Excel work of the agent-authored-scripts tickets ran on the native client (`UIAGENT_BACKEND` unset) without a problem. If A9 breaks again there is no fallback.
- Update 2026-12-15 (ticket 06): the Eclipse task ran on the native client too, the oracle included (the spec had planned the bridge for it): two Script chats, 8 Studio Test runs, a terminal run of the generated Python and the opt-in integration test, all on the same day without an empty tree. Two transient read failures did show up during runs (a snapshot with no window while an editor opened; a COMError while a dialog closed); the Script runner now retries them (`explore/practice.py` `Runner.read`).
- Last checked: 2026-12-15

## A10: One Describe call per Episode is enough to write good Screen cards
- Status: holding
- Why we believe it: an Episode (one dialog chain) shows each State's controls once plus every step as "action + change", which is what a human needs to say what a dialog is for. AutoDroid labels offline-explored screens the same way.
- Evidence (2026-12-11, ticket 14, Eclipse): one call per chain, per three chains and per 25 actions all wrote a card for every State they showed, none malformed. The same screens got the same meaning; bigger batches write shorter purposes. Default set to three chains per call (half the tokens of one chain per call); measurement in ADR 0001 "Episode size".
- What didn't hold (2026-12-11, script-authoring ticket 02, seed + Survey + Practice on Eclipse): cards were good, but the agent named areas on its own: none of the 12 seeded areas was reused (21 area pages), and "Project Creation" vs "Project creation" overwrote one page. Fixed: Describe and Propose are shown the known areas, and names with the same page slug are one area. Two re-runs: 17 area pages, cards and the Capability in seeded areas. Report: `.scratch/semantic-exploration/runs/2026-12-11-ticket02-eclipse-end-to-end.json`.
- Implication if broken: Screen cards stay vague; split Episodes smaller or add a per-State call.
- Last checked: 2026-12-11

## A11: Triage can prune irrelevant branches before they are clicked
- Status: holding
- Why we believe it: Frontier items carry readable labels (menu paths, tab and page names), and a Goal in plain words is enough to rank them; a pruned item is recorded, not lost, so a later Goal can revisit it.
- Evidence (2026-12-11, Eclipse, Goal "create a Java project", real agent via the `claude` CLI): 12 Triage calls pruned 82 items before any click, each with a reason (`File > New > Class`: "creates a class inside an existing project"; Preferences pages Java, Maven, Language Servers …), and none of them fired. Run report: `.scratch/semantic-exploration/runs/2026-12-11-ticket13-eclipse.json`.
- Implication if broken: Exploration clicks more than it needs (slower, more risk), but nothing is lost.
- Last checked: 2026-12-11

## A12: Eclipse has a resettable Sandbox (a scratch workspace)
- Status: holding, with two conditions
- Why we believe it: Eclipse starts on any folder with `-data <dir>`, and deleting that folder resets it. EXAM and vFlash are open: without a Sandbox their Capabilities can only be verified up to the screen before Finish (ADR 0001).
- Evidence (2026-12-11): `WorkspaceSandbox` (profiles/eclipse.json) restarted Eclipse on a fresh copy of a template workspace; Practice verified `create-java-project` on its first attempt, the postcondition being the project's `treeitem` in Package Explorer. A reset costs about 40 s (stop, copy, start, settle).
- What didn't hold as first assumed: (1) a fresh empty workspace is not enough: it opens on Welcome without Package Explorer, so there is nothing to check; the reset copies a template saved with Package Explorer open. (2) Killing `eclipse.exe` alone leaves its WebView2 helpers holding workspace files; the reset stops the process tree and retries the delete.
- Implication if broken: Practice can't verify Capabilities on Eclipse without touching real work.
- Last checked: 2026-12-11

## A13: The vendors' CLIs are a stable enough seam for Studio's chat (sign-in, enterprise, MCP)
- Status: holding
- Choice: Studio drives `copilot --acp` and `claude -p` stream-json instead of calling LLM HTTP APIs (ADR 0002).
- Evidence (2026-12-11, Copilot CLI 1.0.125, Claude Code 2.1.345): both attached the uiagent MCP server per session (Claude reported it `connected`), answered read-only questions from the sample App Model, ran `ui_windows`, and refused `ui_policy` when only the read tools were allowed (Claude via `--allowedTools`, Copilot via `--deny-tool uiagent(...)`). Copilot's `session/new` returned the 17 models the account allows. Claude Haiku wrote a correct Flow from the `delete_project` Capability in 13 s.
- Not yet tested: a GHE.com (data residency) account; a github.com account whose org disables MCP in Copilot ("MCP servers in Copilot" policy), where uiagent tools would be missing.
- Also leaning on it (2026-12-11, script-authoring ticket 12): web research when an app is added runs the CLI's own web search (`claude -p --tools WebSearch,WebFetch`, else `copilot -p --allow-tool web_fetch`) and parses its JSON answer (`explore/research.py`). Tested only with a fake search; the flags and the quality of the answer are not yet checked live.
- Also leaning on it (2026-12-16, exe-blackbox-tests ticket 16): connecting runs `copilot login --device-code [--host]` and reads
  the URL and the `XXXX-XXXX` code from its output by pattern (`studio/connect.py`). That output was never seen (it would mean
  starting a real sign-in); unparsed output is passed on as it is. Also inferred: removing the account from uiagent's
  `COPILOT_HOME\config.json` signs uiagent's Copilot out while the credential store keeps the token. Check both on the first
  real connect ([docs/copilot-connect.md](docs/copilot-connect.md)).
- Implication if broken: a CLI update changes its event format or flags; fix in `studio/providers.py` (tests feed recorded lines).
- Last checked: 2026-12-11

## A14: A Survey of a real app is cheap enough to run unattended
- Status: shaky (2026-12-11)
- Evidence: Eclipse 2026-12 through the bridge backend, profile `profiles/eclipse.json`, no agent: 60 actions → 38 States, 60 Transitions, 10 replays, **415 s**, 535 snapshots at 504 ms average (pass-1 prototype: 60 actions / 136 s / 41 States). New Java Project, New Java Class and Preferences (with 10 of its pages) were recorded; nothing denied fired; 49 data-tree items (Show View, New wizard list) were pruned after two no-change selects. A 40-action run (the integration test) took 290 s for 28 States.
- Why slower than pass 1: about 9 snapshots per action (wait for the dialog, settle, dismiss and confirm it is gone, replays to reach a State), each a full snapshot of the process.
- What the first run taught (fixed): Eclipse builds its own dialogs as `#32770` (only a shell file view marks a system dialog); look-alike wizards (Import/Export/New) need the title in the State key; SWT drop-shadow windows must be ignored; data trees are not pages.
- Evidence (2026-12-11, script-authoring ticket 02, three runs with the real agent): seed + Goal Survey (25 actions) + Practice took 416–479 s and 117–135k tokens each; the probe, which until then never ran in a bounded run (it was skipped after an action-budget stop, now fixed), added about 50 s for 4 forms.
- Used by (2026-12-11, script-authoring ticket 11): Studio's Exploration estimate (`studio/jobs.py`: 7 s per action + 50 s for the forms, 5000 tokens per action with an agent) comes from these runs; if they shift, update its constants.
- Implication if broken: Surveys must be run in chunks (`Budget(actions=…)`, the App Model continues), or snapshots scoped to one window.
- Last checked: 2026-12-11

## A15: Pattern-based sanitizing plus a person reading the report keeps company data on the work PC
- Status: untested on vFlash (built 2026-12-15)
- Bet: paths, user/host/domain names, IPs, IDs, data-file names and (strict mode) window titles, field values
  and list/tree items can be replaced by patterns, and what patterns cannot know (a project name in a button
  label or a Script's own text) is caught by the redact file and by the person who reads the short report
  before it leaves the PC. The report still keeps enough (command labels, roles, AutomationIds, the failed step,
  the controls on screen) for Claude to fix a selector from home.
- Evidence: unit tests on made-up private strings (`tests/unit/test_runlog.py`); a real Notepad run and a real
  Copilot CLI → uiagent MCP session (2026-12-15) gave reports whose self-check found nothing but numbers, which
  are now `<ID>` too.
- Implication if broken: a leak means a wider strict mode (hide every quoted text but an allowlist), at the cost
  of reports Claude can't act on; a report too thin to act on means more diagnostics, never raw logs.
- Last checked: 2026-12-15

## A16: An agent asked to log its run with `ui_log` does so, ending with an honest verdict
- Status: untested with a real model (built 2026-12-15)
- Bet: the MCP `INSTRUCTIONS` and the Copilot test prompt (`docs/prompts/copilot-test.md`) are enough for Copilot
  and Claude to call `ui_log` with a plan, their attempts and a final `result`, and the `ok=false` verdict says
  where they got stuck. That turns an agent run that "just gave up" into a report Claude can act on
  (docs/run-log.md).
- Evidence: unit tests on scripted calls only (`tests/unit/test_runlog.py`); no real agent run yet.
- Implication if broken: without a verdict the report falls back to the last failed tool call, or to "no failure
  found" when no call failed; then the work-side prompt should make the verdict a required last step, or the
  outer Copilot writes it from the inner run's final answer.
- Last checked: 2026-12-15

## A17: Apps run and can be driven on a hidden Win32 desktop without the user noticing
- Status: holds for Notepad++ 8.9.8.1, Eclipse 4.42 and a WinForms app (2026-12-15)
- Evidence: `tests/integration/test_background.py`, from source and from the built exe: the Scripts passed on the hidden desktop while the foreground window was never the app's and the cursor never moved without input. UI Automation even listed top-level windows there while it returned none on the user's desktop (A9, seen again that day).
- Implication if broken: `--background` (docs/background.md) is unusable for that app; run it on the user's desktop, still under `no-input`.
- A locked session works too (A6), but focus and cursor can't be observed in one.
- Not checked: apps started through COM or a broker, GPU-heavy apps.
- Last checked: 2026-12-15

## A18: Every clickable control says it is clickable
- Status: broken, mitigated
- Evidence: vFlash 10 SP3's start page describes "New ..." and "Open ..." as plain text with no action, though a mouse click works (most likely WinForms Labels with a click handler; inferred). A probe on 2026-12-17 with such a Label showed the same entry, and button down and up posted to its window ran the handler while it was visible or parked, but not while it was covered or minimized.
- Mitigation: `ui_act` `click` posts the click to the control's own window when no accessibility action works (`uiagent/clickmsg.py`), after showing a minimized window and bringing a covered one to the front. `tests/integration/test_disguised_click.py` passes on a hidden desktop at 125 % scaling (2026-12-17).
- Implication if broken further: an app that ignores posted clicks, or whose controls have no window of their own (WPF, Electron, canvas), needs the `mouse` policy for them.
- Not checked: vFlash itself, the visible desktop with this code, a locked session. Scripts don't use the message click yet.
- Last checked: 2026-12-17

## A19: An app's reaction to an action shows in its tree within 2 s
- Status: holding for dialogs on Notepad++ and Eclipse; untested on vFlash and on a slow PC
- Evidence: on 2026-12-17 `ui_act` listed the dialog in all 21 openings (Notepad++: 3 dialogs, 3 times each, reply in 0.6 to 1.1 s; Eclipse: 4 dialogs, 3 times each, about 1 s). With the watch, Notepad++'s Find and Save As dialogs were listed every time on a hidden desktop (5 openings each per run), in 0.4 to 2 s on a loaded PC. The demo app's dialog that opens 1.5 s after the press is listed and learned (`tests/integration/test_late_app.py`).
- Used by: `Session._watch` (`WATCH_SECONDS`), the report of `ui_act` and `ui_batch`; `practice.Runner._reacted` (`REACTION`), between two actions of a Script.
- Implication if broken: `ui_act` says "no visible change" although the change is still coming. The reply names the time watched, and the model is told to check or wait before it repeats the action. A Script's next action runs on the old screen; the step before it is marked `no_reaction`, and a `wait` for something only the new screen has repairs the Script.
- Not checked: vFlash, a slow PC, Eclipse with the watch itself.
- Last checked: 2026-12-17
