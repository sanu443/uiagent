# Ticket 06 run report: Eclipse, an agent writes, tests and hands over the Java-project Script

Date: 2026-12-15. Eclipse Platform 4.42.0 (JDT), native UIA client (`UIAGENT_BACKEND` unset; the spec planned the
.NET bridge for the oracle, but Bitdefender blocks `bridge.exe` on this PC, so the native client replaced it and
worked throughout). Studio: its own instance (`UIAGENT_STUDIO_DIR=%LOCALAPPDATA%\uiagent\studio-eclipse`, port 8773).
Author: Claude Code through `py -m uiagent author …` only, saying what a person would say (the task, "Approved. Go on.",
relaying Studio's error line, and empty `say ""` that sends a failed Test run's text to the chat).

## Setup (as a person would, through the Studio API)

- App "Eclipse (playground)": `POST /api/apps` with exe `C:\Users\Administrator\tools\eclipse\eclipse.exe`, process
  `eclipse.exe`, window `^uia06play -` (only the sandbox instance matches; the user's own Eclipse on `eclipse-ws` was
  open the whole time and never touched).
- Playground Project: `POST /api/apps/eclipse-playground/projects {path: %LOCALAPPDATA%\uiagent\sandbox\uia06play,
  playground: true}`, the folder a fresh copy of `sandbox\eclipse-template`.
- Not through the API: the App Model's `profile.json` (`"open_project": ["${app_exe}", "-data", "${project}",
  "-nosplash"]`, so Studio starts Eclipse on the playground), written by hand (no route writes it). The fresh start
  (stop the sandbox Eclipse by pid, recopy the template) was also done outside Studio: a Test run doesn't reset.

## Results

| | Copilot (default model) | Claude (sonnet) |
|---|---|---|
| Author turns (`say`) | 5: the task; "Approved. Go on."; relay "not saved: unknown state 'expanded'"; 2 × `say ""` (failed Test runs) | 1: the task |
| Approvals | 1 (Finish), only because of a Studio bug (below) | 0 |
| Agent time | ~65 s + ~6 min + 20 s + 69 s + 59 s | 154 s |
| Agent tools | 52 `ui_act`, 8 `ui_snapshot`, 7 `ui_attach`, 5 `ui_map`, `ui_menu`, `ui_read`, `ui_capability`, file views of the App Model | 7 `ui_batch`, 6 `ui_map`, 2 `ui_snapshot`, `ui_act`, `ui_find`, `ui_attach`, Read/Glob (found Copilot's draft in the App Model) |
| Revisions | 3 (rev 1 = after the `expanded` fix) | 1 |
| Test runs until it passed | 6 (4 failed, 1 aborted by my regression, then 2 passed) | 2, both passed |
| Passing runs from a fresh start | 109.7 s, 133.8 s (58 steps) | 124.5 s, 128.7 s (58 steps; the second with greeting "Good morning from Claude") |
| Oracle after each passing run | everything there (×2) | everything there (×2) |
| Published | revision 3 | revision 1 |
| Script | `workspace/apps/eclipse/scripts/set-up-a-small-java-project/` | `…/set-up-a-small-java-project-2/` |

Also: the Copilot Script's generated Python ("Show code") run from the terminal with `--param project_name=TermDemo
--param "greeting=Hi from the terminal"` passed (160 s wall), oracle OK; an instrumented run outside Studio passed in
116 s; the opt-in integration test (`UIAGENT_ECLIPSE_AUTHORED=1`) reran both Published Scripts on fresh Eclipses and
the oracle: 2 passed in 326 s. Negative check: the oracle on a fresh workspace reported all 11 items missing.

## What failed and why (Copilot's Test runs)

1. Step 3 `Type <workspace> into Location:` → **uiagent bug**: `AttributeError: 'EditWrapper' object has no attribute
   'iface_legacy_iaccessible'` (pywinauto 0.6.9 has no such attribute; every LegacyIAccessible fallback crashed).
   Fixed (`actions._legacy`, 7b2a3a0). Underneath, the agent's mistake: Location is disabled while "Use default
   location" is ticked. The agent's repair unticked it.
2. Step 5 Finish disabled → agent's mistake: it typed the workspace folder itself as the project location (overlaps
   the workspace). Repair: dropped the Location step, default location (the agent explained it as module-info, which
   was not the cause).
3. Step 54 `Click Save` → **uiagent bug**: `IndexError` when a snapshot caught Eclipse with no window (an editor
   opening). Fixed (`Runner.read` retries, bafe698). Rerun without telling the agent.
4. Step 27 `Wait for New Java Class to close` → **uiagent bug**: UIA `COMError (Unspecified error)` while the dialog
   vanished during the snapshot. Fixed (b0123fb).
5. (aborted, HTTP 400 "CoInitialize has not been called") → my own regression from fix 4 (importing comtypes on a
   request thread); fixed (828afee). Not counted as a Script failure.

Other Studio bugs found and fixed on the way (all general, TDD, unit suite green after each):
- **The playground chat was never a Sandbox** (Copilot had to ask approval for Finish): Studio looked for the
  workspace name in the windows' UIA Names, but SWT names the shell "Eclipse SDK"; only the Win32 caption says
  `uia06play - Eclipse IDE`. `projects._titles` now reads both (ff151f8). Without it every Test run would also have
  been answered "may have another Project open".
- **A chat's agent could attach to any window**, e.g. the user's own Eclipse beside the playground's. A chat's MCP
  server now gets the app's window pattern/process and `ui_attach` uses them (1e85247).
- **"Show code" Python had `app: {}`** for an agent's Script, so it could not attach from a terminal; now filled from
  the app record as runs/exports do (3a7d4fd).
- Copilot's first draft used `state: "expanded"` (not a Script state); Studio refused it with a clear line, the agent
  fixed it after one relay.

## Methods per step (both Scripts, 58 steps each)

Measured on the Copilot Script by wrapping the action functions (`copilot-methods`, 2026-12-15):

| Steps | Technique | Method |
|---|---|---|
| 7 × `menu` File > New > Java Project / Package / Class / Folder / File | native Win32 menu | `WM_COMMAND` posted through the HMENU |
| 14 × `set_value` (wizard fields, the 3 editors' whole text) | UIA pattern | ValuePattern |
| 9 × `click` Finish / Save | UIA pattern | Invoke |
| 7 × `click` tree item | UIA pattern | SelectionItem |
| `check` / `uncheck` | UIA pattern | Toggle |
| `expand` project | UIA pattern | ExpandCollapse |
| `wait` / postconditions | read only | snapshot |

No keyboard, no mouse, no focus change. Claude's Script uses the same step kinds (18 `set_value`: it also types
`<project>/src` into each wizard's Source folder, which makes it independent of the tree selection). **Context menu:
neither agent needed one**: File > New > Folder exists in the native menu bar. Checked separately on the run's
result: `context_menu` on `treeitem "ScriptDemo"` → `New > Folder` → "notes" created, 4.5 s, headless
(`WM_CONTEXTMENU`), as in ticket 03. **Editor text** went through ValuePattern on SWT's StyledText (`pane
"<File>" >> edit`), replacing the whole file; Save through the toolbar button's Invoke.

## Copilot vs Claude

Claude needed one turn and no repair, but it is not a blind comparison: it ran second, on the same App Model and GUI
map, and read Copilot's draft (Read/Glob on the Script folder; `ui_map` screen cards from Copilot's session). It also
ran its whole workflow live through `ui_batch` before handing over, and named its own limits (a `"` in the greeting
breaks the Java string; README line fixed). Copilot explored step by step with `ui_act`, made two real mistakes
(Location field) and one format mistake (`expanded`), each repaired from the failure text alone; its tool lines carry
no input through ACP (shown `{}` by the client). Both Scripts are Project-scoped (`scope: project`, the playground).

## Did everything go through the Studio API?

Authoring, Approvals, Test runs, repair hand-off, Show code and Publish: yes, only `py -m uiagent author …` (Studio
routes the page uses). Outside the API: the App Model's `profile.json` (no route writes it), the fresh start (Studio
has no Sandbox reset), starting Eclipse for the authoring chats, and the oracle (by design: independent, read-only
UIA tree + files, `tests/integration/test_eclipse_authored.py`).

## Evidence and cleanup

- Transcripts: `workspace/apps/eclipse/scripts/<id>/chats/*.json` (copied from the run's App Model with the
  revisions and `published.json`).
- `eclipse-06/`: the author client's output per turn and Test run (`copilot-t3..t5`, `copilot-run1..6`,
  `claude-t1`, `claude-run1..2`; the first two Copilot turns were printed, not saved: they are in the chat JSON),
  the oracle outputs, the per-step methods, the terminal run, the context-menu probe, the integration test result,
  and Studio's run records (`run-records/<script>/runs/*.json`).
- Removed afterwards: the sandbox Eclipse processes (by pid), the playground workspace and its ScriptDemo/TermDemo
  projects, the run Studio (process and `%LOCALAPPDATA%\uiagent\studio-eclipse`), the integration test's temporary
  workspaces. Bitdefender: nothing blocked or killed during this work (no bridge, no compiler, plain file copies).
