# Blocking points and limitations

Read this before relying on uiagent for a new app or an unattended run, or before changing the
parts listed. Status words: **blocking** = the workflow can't do it today; **limit** = works, with a
known cost or gap; **risk** = may misbehave, not proven either way. Evidence for the design bets is in
[ASSUMPTIONS.md](../ASSUMPTIONS.md). Reviewed against the code on 2026-12-11.

## Blocking points

| # | Point | Why | Way out |
|---|---|---|---|
| B1 | Apps that expose nothing to UIA: custom-drawn canvases, many games, some Qt/OpenGL apps, Java **Swing** (it speaks Java Access Bridge, not UIA) | The whole design reads the UIA tree. An empty tree means nothing to find | `keyboard`/`mouse` policy by keys and tree-derived positions, `ui_screenshot` (the model has to read pixels), or a different backend (JAB for Swing) |
| B2 | Elevated (administrator) target apps | Windows UIPI: a non-elevated process can't automate an elevated one | Run the MCP server elevated (the project's goal is "no admin") |
| B3 | Drag and drop, gestures, drawing | There is no UIA pattern for them. The `mouse` policy only clicks | Not implemented |
| B4 | Several apps in one task | A `Session` holds one attached process. Attaching another replaces it (refs cleared, map switched) | Re-attach between apps, or add multi-session support to the server |
| B6 | UWP / XAML apps hosted in `ApplicationFrameHost` (Windows **Settings**, checked 2026-12-14) | The frame is found, but on this PC the page (a `Windows.UI.Core.CoreWindow` of `SystemSettings.exe`) showed no children to any client: pywinauto 0 nodes, the .NET bridge only the frame, PowerShell's managed client an empty pane. Same day Notepad's XAML tree read fine and Edge's page was empty too, so it is in the A9 family, not a selector problem | Not worked around on purpose: uiagent's architecture is not changed for one app. Re-check from a normal terminal or after a reboot. Facts: `workspace\documentation\windows-settings\notes.md` |
| B5 | Long operations inside one tool call (`ui_explore dialogs=true` takes up to ~25 × (4 s wait + 5 s dismiss)) | The stdio server is synchronous: no progress, no cancel. The client's tool timeout may fire first | Keep `limit` small, use `include=` |

## Limits of the workflow

**Speed and turns**
- By default every `act` reads the whole app twice (resolve, and after the action for the change report). Resolving
  a missing target polls a whole read every 0.25 s. About 0.4–0.7 s per read on Eclipse (ASSUMPTIONS A4).
  `ui_act` with `changes: false` (`--no-changes`) skips the read after the action and its report; a ref from the last
  snapshot is then read alone with its subtree, when its control has a runtime id of its own (Win32 menu bar items
  have none: looked up in a whole read). Waits (`ui_wait`, `ui_verify`, `expect`) whose targets are all such refs
  read only those controls; a ref that no longer answers, or a selector, reads the whole app. `ui_act` and waits by
  selector always read the whole app, because their replies carry refs and only a whole read gives refs out.
- **Apps with very many elements work, but the time of a step grows with the whole tree** (measured 2026-12-16 on a
  WinForms window with a long ListBox): the app's UIA provider needs about 1 ms per element, so a snapshot took about
  1.5 s at 1,100 elements and 4.5–6.5 s at 5,100; `ui_act` (two snapshots) 11 s and a Script's click + `expect`
  11 s at 5,100. Fetching fewer properties hardly helps (the name alone costs 70 % of all 34): the app walking its
  elements is the cost. uiagent's own work on a tree is near-linear (refs, map learning and diff together under
  0.5 s at 20,000 elements; `tests/unit/test_big_trees.py`). A Script step reads the app once before acting, and an
  `expect` that already holds reads it once. Toolkits that virtualize (WPF, WinUI, Excel's grid) expose only the rows
  on screen, so a big document there is not a big tree.
- **A Script step asks the cheapest source that can tell** ([adr/0006](adr/0006-ask-the-cheapest-source-that-can-tell.md);
  `uiagent/windowlist.py`, `practice.Runner`):
  - *The main window* (for `menu` steps) is the one whose menu bar has items, known from Windows in microseconds. No tree is read
    for a `menu` step, unless several windows have a menu at the first step, the app doesn't answer, or another action follows
    (its reaction is seen by comparing).
  - *A wait* looks at the app's window list every 20 ms while it sleeps, and reads at once when a window came, went, was renamed,
    enabled or disabled. A change inside a window is seen at the next read, every 0.25 s as before. An app that renames a
    window all the time (a percentage in its title) wakes a wait at once the first time, then after longer and longer pauses, up to
    the 0.25 s.
  - *One window is read* when the target starts with `window "X"` (a name, also with wildcards; no `:nth`, `:visible`, `label` or
    `title` in that first step) and exactly one top-level window has that title: by its handle, at any app size. Not when
    something with a handle inside the app's windows has that title too (an MDI child, also a button "Find" in a window "Find").
    With none or several, on apps of 1,000 elements or more (`SCOPE_FROM`) a condition search finds every Window element
    wherever UIA nests it and those named X are read; it still walks the whole app (1.8 s beside a 5.7 s whole read at
    5,000 elements), so smaller apps, and windows holding half the app or more, are read whole.
  - *A window that isn't listed yet* gets up to 0.25 s before the first read, right after an action 0.5 s. So a target in a window that only UIA knows (no
    window handle) costs up to that much more per step.
  - *The tree of a `wait`, `expect` or `read`* serves the next step for 0.5 s if no action was sent, no window changed and the app
    answers. What it shows can be that old; it never fails a step. The one action that leaves it usable is a file dialog's name,
    which was read back: the next action (`click` Save) uses the same tree, a check or a `read` never does.
  - The answer is a whole read's: several matches in windows found through UIA (their order may differ), a window gone
    meanwhile or a selector that doesn't name its window make the step read the whole app. The one exception is in the ADR. A
    failed scoped step reports the changes inside those windows and the open windows of a whole read. Practice reads whole apps.
- **A Script, measured 2026-12-17** with `tests/integration/measure_script.py` ("Create hello.txt" on an own Notepad++ on a hidden
  desktop, seconds), before (1288834, median of 5) and after (median of 25), one after the other with other work on the PC:

  | Step | before: reads + menu | after | whole step before → after |
  |---|---|---|---|
  | File > New | 0.13 + 0.51 | 0 | 0.92 → 0.28 |
  | type into the editor | 0.12 | 0.15 | 0.37 → 0.40 |
  | File > Save As... | 0.13 | 0 | 0.41 → 0.29 |
  | wait for Save As | 0.77 | 0.65 | 0.80 → 0.70 |
  | type the file name | 0.60 | 0 | 0.85 → 0.25 |
  | click Save | 0.58 | 0.45 | 0.83 → 0.70 |
  | wait until it is gone, check the title | 0.26 | 0.15 | 0.26 → 0.15 |
  | **the Script** | 2.61 + 0.51 | 1.43 | **4.45 → 2.79** (2.65 in 5 more runs) |

  1.25 s of what was left was the pause of 0.25 s after each action, since replaced (below). On Eclipse (a new workspace) opening New > Project, filtering
  and cancelling took 4.38 → 1.66 s (median of 5); the Excel table-and-sort Script 38 → 20 s (median of 3).
- **Measured 2026-12-16** with `tests/integration/measure_reads.py` (median of 3, seconds, on its own hidden
  desktop; the WinForms demo with 5,000 rows, Notepad++ and Eclipse on new settings/workspace). Before = branch
  `http-api` at 7a2353a (UIA timeouts of ticket 03 in), after = this change (scoped reads, `changes: false`,
  `AutoSetFocus` off, see "A hung app"), one run after the other. Each Script step runs as its own Script run, so a
  run's one-time cost (reading the main window's menu, about 0.5 s on Notepad++) is in every step number.

  | Case | demo 5,032 before → after | Notepad++ 71 | Eclipse 141 |
  |---|---|---|---|
  | one whole read | 3.6 → 3.5 | 0.11 → 0.11 | 0.34 → 0.65 |
  | `ui_act` click by selector | 7.0 → 8.4; `changes: false` 3.9 | 0.57 → 0.56; 0.43 | 0.96 → 1.62; 1.04 |
  | `ui_act` by ref (demo, Notepad++: click; Eclipse: focus) | 8.5 → 7.3; `changes: false` 0.31 | 4.1 → 0.54; 0.31 | 2.95 → 3.53; 2.97 |
  | Script step + `expect` (menu Help > About, expect the box) | 7.1 → 5.4 | 1.06 → 1.05 | 1.5 → 1.7 |
  | Script `wait` for the box's button | 3.4 → 1.1 | 0.56 → 0.67 | 0.64 → 1.08 |
  | `ui_wait` (by selector, unchanged) | 3.8 → 4.2 | 0.13 → 0.14 | 0.40 → 0.86 |
  | Script click + `expect` gone | 13.6 → 2.7 | 2.9 → 1.0 | 3.3 → 1.75 |

  What changed by design: the demo's Script steps (its windows read alone), the `changes: false` rows (the ref read
  alone: 0.31 s on a 5,000-element app), and every action (AutoSetFocus off: a pattern call 0.3 s instead of about 2 s,
  which is the click + `expect` gone row and Notepad++'s by-ref row). Eclipse's numbers moved with the PC's load in the
  after run (its whole read itself went from 0.34 to 0.65 s); its focus by ref is the focus call itself (about 2.5 s,
  not the reads). A Script step's first read stays whole (the size is known from it).
- **UIA change events as a wake-up for waits and `tree --watch`: tried and rejected** (2026-12-16, on the hidden
  desktop, StructureChanged, WindowOpened/Closed and Name/IsEnabled/IsOffscreen changes on the app's windows, About
  box opened and closed by menu 5 times each). The WinForms demo raised events in 10 of 10 changes, 0.01–0.32 s
  after the action; Notepad++ and Eclipse raised none in 10 of 10 (their UIA comes from Windows' Win32/MSAA proxy,
  whose events did not reach the client there; cause inferred, not looked into). A wake-up that works for some apps
  saves no read on the others, so waits and the watch keep polling.
- **`uiagent tree`** (the whole tree as JSON; [tree.md](tree.md)), measured 2026-12-16 with the built exe on the hidden
  desktop: one read (`read_seconds`) of Notepad++ (71 elements, 29 KB of JSON) took 0.13–0.26 s, of Eclipse on a new
  workspace (141 elements, 64 KB; 179 with the New Project wizard open) 0.54–0.65 s alone and up to 1.2 s while another
  process ran a Script on it. Each command from the exe also takes about 0.3 s to start (the folder build;
  the one-file exe took about 2 s: [release.md](release.md#start-time)); `--watch` pays the start once and then reads every `--interval` (0.2 s) after a read. A state shorter than a read
  plus the interval can be missed.
- Through the engine (`POST /api/read/...`, [sessions-api.md](sessions-api.md#reads-and-the-tree)) a read costs the read
  plus a pipe message of a few ms: no process starts per read.
- Model turns still dominate wall time. The fast path (`ui_map` → `ui_goto` → `ui_batch`) only helps on
  screens the map already knows.
- Virtualized lists and grids show only the rows currently realized. ItemContainer/ScrollItem
  lookup isn't implemented, so off-screen rows can't be found by name.

**What the tree can and can't tell**
- Verification only reads the tree. Effects outside the app (a file written, a build result) are
  visible only if the app shows them.
- `render` and `opened` truncate (`max_nodes`; 80 for opened windows). Truncation is announced,
  but the model has to ask for more.
- Menus that don't open on screen need a native Win32 menu bar (Win32, MFC, WinForms `MainMenu`, SWT). A menu bar the app draws
  itself (WinForms `MenuStrip`, WinUI 3 in Windows 11 Notepad, checked 2026-12-16; WPF, Electron: not checked) is
  opened by `ui_act` and by a Script's `click`/`expand` step through its item's UIA Expand or Invoke
  (`actions.open_drawn_menu`), without focus; only if that fails is `keyboard` needed. WinUI's Expand returns only
  after about 2 s; a call still running is given up to 3 s more before it counts as failed.
- **Disguised controls** (a text with a click handler, such as "Open ..." on vFlash's start page; 2026-12-17). `ui_act`
  `click` and a Script's `click` step, on both UIA clients, post button down and up to the control's own window (`uiagent/clickmsg.py`, method `message:click`) when every
  accessibility action failed or none exists. Its limits:
  - Only for a control with a window of its own (WinForms, Win32). The controls of WPF, Electron and canvas apps have
    none, and the click never goes to a parent window by position: it could press something else.
  - A minimized window is shown and a covered one brought to the front, without activation, because WinForms ignores the
    click otherwise. The window stays there. Under a window that is always on top the click is refused.
  - Refused behind a modal dialog (named in the error): a posted message would get through where a user's click can't.
  - "ok" means it was sent. A plain caption takes it too and does nothing; the reply then says "message click sent, nothing
    changed". A control that changed something is marked `{clickable}` from then on ([gui-map.md](gui-map.md)). The mark is only as
    good as that change: something else that changed at that moment marks it too, and nothing takes the mark away.
  - Left click only. An app running as administrator takes none from a normal uiagent (B2).
  - `ui_act` (and what runs through it, `ui_batch` and recipes) and Scripts use it. Surveys and Practice never do: they press no text that the app doesn't call clickable.
    (A WinForms button they do press with a posted `BM_CLICK`, as everyone does: an Invoke would make the dialog it opens unreadable, below.)
  - In a Script such a click fails its step when nothing changes within the step's timeout (10 s unless given), unless the step's own `expect`
    or a `wait` / `expect` right after it decides. Only the windows the target was searched in are compared (and the list of
    windows), so an effect elsewhere needs such a check. Any change counts: a clock makes a click on a caption pass.
  - The GUI map doesn't learn from Scripts: they have no Session.
  - Proven on the WinForms demo (`-StartPage`) on a hidden desktop. Not tested: vFlash, a locked session, and with this
    code the user's own desktop, where alone Windows can show that the foreground window stays.
  - Rejected: code injected into the app (.NET reflection: security software is likely to block it), OCR or OmniParser
    (pywinauto is the only dependency allowed), running the app in a VM (IT policy).
- **Controls missing from the tree entirely** are an open point: uiagent can't find them. Walking the keyboard focus or
  comparing with OCR were not tried.
- **UIA's Invoke holds up UI Automation while a WinForms dialog is open** (measured 2026-12-17 on the demo app, hidden
  desktop). WinForms' Invoke (a button, an item of a `MenuStrip`) returns only when the click's handler has ended. While it
  runs, UIA gives no new answer about that process: every read failed after the connection timeout (2 s; 22 s with the
  timeout at 20) with the COMError -2146233083, for each of its windows, also one of another thread. A second process needed
  53 s for one read, after the first one's call had already been given up. All came back when the dialog closed. The legacy
  default action does the same; the same press posted as a message doesn't. So the app's side is what is held, not
  uiagent's client, and nothing in it is particular to a hidden desktop: expect the same on the user's desktop (not tested
  there).
  - So `actions.click` presses WinForms buttons with a posted `BM_CLICK`, and an item of an open `MenuStrip` menu with a posted
    click in its drop-down window (`clickmsg.press`; methods `bm_click`, `message:menu_item`), for `ui_act` and Script
    steps. The demo's "About..." by `ui_act`: 6.5 s without the dialog before, 0.6-0.9 s with the dialog listed after.
  - Still by Invoke, so a dialog they open is still not readable until closed: WinForms toolbar buttons (they have no
    window of their own), buttons a component library draws itself, and everything through the .NET bridge.
- **A disabled control or menu item is waited for** by `ui_act`, within its `timeout` (5 s unless given), so a call on one that never
  becomes enabled fails after that time, not at once ("was found but is still disabled after N s"). A missing native menu item still
  fails at once. A disabled item of a right-click menu does too.
- **An action step of a Script waits the same way**, within its `timeout` (10 s unless given), until its control is there *and* enabled;
  a `menu` step also while the item is missing or the window has no menu yet. So a step on a control that never becomes enabled, or
  a misspelled menu path, fails after the timeout, not at once. Not waited for: `close`, a checkbox that is already as wanted, a
  path that ends at a submenu, a disabled item of a right-click menu. `type` and `keys` wait too, although a posted key may
  reach a disabled control: an app usually ignores it.
- **The change report is the first visible change, not the last** (`Session._watch`, 2026-12-17). `ui_act` answers when the tree
  first differs, so it can miss what follows (a status text first, the dialog a second later), and anything else that
  changes meanwhile (a clock, a progress bar) ends the watch too. For a certain result give an `expect`.
  - "no visible change ... after watching it for N s" is not proof either: an app slower than 2 s (A19) changes later. Such
    an action now takes 2 s longer than one that changes something; `changes: false` skips it.
  - Notepad++ on a hidden desktop, median of 5, before and after: open Find 0.69 → 0.44 s, new tab 0.58 → 0.32 s, open Find
    with an `expect` 0.91 → 0.42 s, Select All (nothing visible) 0.59 → 2.45 s. The Save As dialog takes as long as it takes to open
    (1.5 → 1.4 s). Every dialog was complete in the first read that showed it.
- **Between two actions a Script, a recipe or a `ui_batch` waits for the first visible change**, at most 2 s (2026-12-17, wait-for-the-app
  ticket 05). That lowers the risk of acting on the old screen and can't remove it:
  - Anything that changes counts: a clock, a percentage in the title, a button that turns grey before the page turns. Only a `wait` for
    something that the new screen alone has is sure. A moved focus doesn't count.
  - A Script compares the windows that the step's target was searched in. A change elsewhere is missed unless a window came, went
    or was renamed: the step then costs 2 s and is marked `no_reaction`, wrongly. So does an action that really shows nothing.
  - Where a check follows, the app gets the old pause (0.25 s, `ui_act` 0.3 s) only if a check may have held before the action: it could
    pass on the old screen. An app slower than that still lets such a check pass: check for something only the new screen has.
  - Typed text that the control doesn't tell (a Scintilla editor) is taken to have arrived after the old pause, or at once before a `menu`
    step, whose command is posted to the same queue.
  - Measured 2026-12-17 on a hidden desktop with other work on the PC, old and new code in turn, medians in seconds: "Create
    hello.txt" 2.6 → 1.9 (4 times 5 runs each), then 1.6 to 1.7 when the tree also served `click` Save (29 runs; again 1.55 to 1.69 in 20 runs after the code review's fixes), Notepad++ new-tab 1.56 → 1.00 (5), Eclipse's New Project dialog 1.73 → 1.13 (10),
    Eclipse "Set up a small Java project 2" 38 to 57 → 24 to 30 (3), Excel table-and-sort 27.5 → 21.8 (3; the load varied, pair by
    pair 27.5/27.8, 28.2/20.0, 21.9/21.8: no slower). No step of them was marked. Not measured: Windows 11 Notepad, which
    would reopen the user's own tabs.
  - Rejected: UI Automation events as the signal (above), guessing from loading texts, progress bars or the mouse cursor whether an app
    is busy, a speed setting per PC, adding `expect` steps to saved Scripts.
- **A write can be lost while the app swaps a control** (Notepad, 2026-12-16: for about 0.5 s after a new tab the
  tree still shows the old tab's editor). After a Script's `set_value` with a non-empty value, the Runner reads the
  control back once (one more read of the app per such step; not for a file dialog's name, already read back) and, while it is empty, finds it again and writes
  again (up to 3 times). A control showing any other value (its own form of it, such as `\r` for `\n`) is not
  retried; the step's own `expect` says if it is wrong.
- Right-click menus (`context_menu`, `uiagent/contextmenu.py`, checked 2026-12-15) open without the mouse only if the
  control reacts to a window message: `WM_CONTEXTMENU` (Eclipse/SWT trees: yes; Excel's grid: no), else the Apps
  key posted to the app thread's focus window (Excel: yes). A native Win32 popup (`#32768`) is then fired through
  its menu handle; any other menu (Office) through UIA Invoke/Expand. The menu is drawn on screen for about half a
  second, without focus change. The command goes to the control's top-level window: an app whose popup belongs to
  the control itself would ignore it (none seen yet). Controls that react to neither message need `keyboard`
  (Shift+F10). Opening and reading Office's menu takes several seconds (each check snapshots the whole window).
- **A pattern call that succeeds is not proof** (Excel, checked 2026-12-15). `set_value` on an Excel cell, on the
  Save As dialog's file name box, and SelectionItem `select` on the items of a NetUI combobox (Excel's Sort dialog)
  all return without error and change what the UIA tree shows, but the app's own data does not change. The
  file name is taken care of (below). For the rest, the
  way without input that works is the keyboard's, as posted window messages: `type` (characters as `WM_CHAR`, `\n` and
  `\t` as Enter/Tab, `{F12}`-style named keys) and `keys` (single named keys) under `no-input`
  (`uiagent/keymsg.py`). They go to the control's own window, else its nearest ancestor's (Excel's grid has none in
  UIA; its XLDESK/XLMAIN ancestors pass the characters to the active cell), after selecting the control through
  UIA. Posted messages are fire-and-forget: a Script reads the value back with `expect`. Limits: no chords (a
  posted message can't hold Ctrl/Alt down; those need `keyboard`), a pause of 0.25 s after each key (Excel drops
  the first character typed right after Tab/Enter otherwise), and in a dialog a plain letter can fire a button's
  mnemonic (typing "Salary" into the Sort dialog's combobox pressed "Add Level" on the "a"). Details:
  `workspace/documentation/excel/notes.md`.
- **The file name of a file dialog** (`uiagent/filedialog.py`, measured on Notepad++ 2026-12-17): a Save As dialog shows
  a name written by ValuePattern and saves under its old one. So `set_value` there posts the name as characters over the
  old one and reads the box back until it holds (about 0.2 s for a 90-character path); one that doesn't hold fails. The
  box is known by its window (an Edit in a `#32770` inside a `FloatNotifySink`, or with id 1148 or 1152), not by its
  language. `type` there does the same with the text before the first special key: a dialog selects its suggested name a moment
  after it filled it in, and a Script that typed before that saved "hello0.txtnew 2" while every step said ok (2026-12-17). Only
  with the caret behind text that is there does `type` add to it. Not recognized: a dialog the app draws itself. Whether the folder exists is for the dialog to say, after Save.
- **`type` on a whole window** goes to the window's focus control, which Windows tells per thread, also on the hidden
  desktop and without a focus change. An app in the background may have none: then the step fails and asks for the control.
  `keys` on a window still go to the window itself (an accelerator or Escape is handled there), and nothing checks that
  anybody took them.
- **Names are exact.** Wildcards exist only in a window's quoted name; a `*` in another control's name is itself
  (`script.warnings` tells when it looks meant as a wildcard; the save is not refused, because a published Script may
  hold such a name). A failed step names at most three controls of the role it asked for, not why none matched.
- Physical input (`keyboard`/`mouse`) needs an unlocked, interactive session and takes focus from the
  user. Background runs work with the session locked (2026-12-16); on the user's own desktop that is
  untested (A6). Nobody can watch the focus or the cursor then: Windows reports neither.

**Agent-authored Scripts in Studio** (Eclipse, ticket 06, 2026-12-15; report in
`.scratch/agent-authored-scripts/runs/eclipse-06.md`)
- A Test run does not reset the Sandbox. "Fresh start" (app closed, playground recopied from its template) is done
  outside Studio; Studio then starts the app on the playground only when the App Model has a `profile.json` with an
  `open_project` (or `new_instance`) command, which no route or agent tool writes (set by hand; `workspace/apps/eclipse/profile.json`).
- Chats of one app share its App Model, its Scripts and the per-process GUI map: the second chat (Claude) found the
  first one's (Copilot's) draft and Screen cards. A provider comparison on the same app is not blind.
- A run record has no method per step (pattern, native menu, context menu, keys); finding it needs instrumenting the
  actions. The Backend used by Scripts is always `no-input`, so a Script step never falls back to physical input.
- The agent writes whole source files through the editor's ValuePattern (Eclipse StyledText): fine for a fixed
  text, but a Parameter value with `"` or `\` lands unescaped in the Java string.

**Agent-made Scripts by commands only** (Notepad++ and Eclipse in the background, 2026-12-16; report in
`.scratch/headless-parity/runs/09-agent-made-scripts.md`)
- A chat on the playground makes a Project Script whose Parameter default is that PC's playground path. To use it
  elsewhere, ask in its chat to make it general.
- A failed run leaves the app where it stopped. `background close` closes an open dialog, then the app; if that asks
  about unsaved work the app stays open, and `--force` loses that work.
- Eclipse writes to the user's own files whatever its workspace: a log per start in its `configuration` folder and the
  workspace's path in `~\.eclipse\org.eclipse.oomph.setup\setups\locations.setup`.

**Memory**
- Refs live only for one MCP session. The map and recipes are what persist.
- Recipes and map selectors break when the app's UI text changes: new version, other UI language,
  renamed controls. The error lists candidates, but nobody updates the file automatically.

<a id="gui-map"></a>
## A hung app

An app whose UI thread doesn't process messages (blocked in a handler, or busy) can't be read, and UI Automation doesn't
say so: measured 2026-12-16 on the demo app blocked in a timer handler (`tests/fixtures/demo_app.ps1 -HangAfter`), the
first read waited exactly the transaction timeout (10.0 s with uiagent's 10, 20.0 s with Windows' default 20) and then
returned **a shortened tree with no error** (2 of 13 elements); later reads came back at once with the same few elements.

- **Timeouts.** `_uia.py` replaces pywinauto's client (`CUIAutomation`, which has none) by a `CUIAutomation8` one with
  `ConnectionTimeout` 2 s and `TransactionTimeout` 10 s (`_uia.TIMEOUTS`; `UIAGENT_UIA_CONNECTION_TIMEOUT` /
  `_TRANSACTION_TIMEOUT` in seconds). 10 s is far above a whole Eclipse read (about 0.6 s) and halves the wait on a hang.
- **Refusing instead of a shortened tree.** Every read of `uiagent/reads.py` (the reading commands and the engine's read
  routes) first and last asks each UI thread of the app's top-level windows for a `WM_NULL` (`SendMessageTimeout`,
  `SMTO_ABORTIFHUNG`, the connection timeout): a thread that doesn't answer gives `_uia.NotAnswering` ("... does not
  answer: its window 0x... handled no message within 2 s"). Measured: 2.0 s for the first read after the hang began, 0.0 s
  once Windows counts the window as hung; a hang that starts within a read costs up to the transaction timeout plus 2 s.
  `tests/integration/test_hung_app.py` (`UIAGENT_BACKGROUND=1`) measures it on the hidden desktop.
- **Actions and Script steps check too.** `Session.act` checks before it reads or acts (also with `changes: false` and a
  ref read alone), and so does every whole read of a Session (`ui_*` tools) and of a Script step
  (`PywinautoBackend.snapshot`, `snapshot_scope`), through `snapshot.check_answering`. A Session refuses with
  `NotAnswering` once its resolve timeout is over; a Script step fails with "the app's UI could not be read: ... does not
  answer". A call that still hangs is ended by killing its session ([sessions-api.md](sessions-api.md#when-a-call-hangs)).
  An app with no window at all (a console) is never "not answering".
- **An action that blocks the app is sent, not failed** (http-api ticket 12: a flash run on vFlash's UI thread). A
  pattern call that doesn't return within 1.5 s is left running (`actions._call_with_timeout`, the `BUSY` method);
  when the app then answers no message, `Session.act` answers `ok: true`, `busy: true` and a `note` (change
  `BUSY_CHANGE`; an `expect` is not checked, `verify.busy`), and a Script step `busy: true` (`PywinautoBackend.act`
  answers `"busy"`, `practice.Runner.busy`, `script.BUSY_NOTE`; kept in the run record). Nothing sends it again: the
  next action is refused with `NotAnswering` before it touches the app, and the next Script step's reads wait the app
  out within its timeout. A click that opens a modal dialog also blocks its pattern call, but the app answers: no
  `busy`. Measured 2026-12-16 on the demo app (`-BusyClick 15`, hidden desktop): the session's click came back busy in
  6.2 s, the app answered after 15.3 s, a Script's click step passed busy and its `wait` waited, one press per click.
  `tests/unit/test_busy_action.py`, `tests/integration/test_busy_click.py` (`UIAGENT_BACKGROUND=1`).
- **Exploration waits a moment.** A Survey, its form Probe and a Project's read-only look read through
  `explore/backend.py` `answered_snapshot`: an app that doesn't answer (Notepad++ just started is busy for a few seconds)
  is waited out for up to `ANSWER_WAIT` (10 s), read again every half second, then the run fails with `NotAnswering`.
  Only Exploration waits: a Session action or tool call still refuses at once.
- **`IUIAutomation2.AutoSetFocus` is off** (`UIAGENT_UIA_AUTO_SET_FOCUS=1` turns Windows' default back on). Measured
  2026-12-16 on the hidden desktop (Toggle, SetValue, SelectionItem.Select through `ui_act` under `no-input`, 3-5
  controls per app): with it on, every pattern call took 1.8-2.3 s, with it off 0.3 s, on the WinForms demo, Notepad++'s
  Find dialog and Eclipse's Preferences alike. Eclipse's Win32 focus moved in 3 of 3 calls with it on and 2 of 3 with
  it off (the toggle and the radio button: SWT moves the focus itself when a button is selected). The demo and
  Notepad++ had no focused window on the hidden desktop either way, so a focus move could not show there. Not
  measured on the user's desktop.

## GUI map (button tree)

| # | Kind | Issue |
|---|---|---|
| M1 | limit | **Screens are keyed by window title.** Dialogs with dynamic titles ("Properties for Foo", "Untitled - Notepad", a file name in the caption) become a new screen for every title. `find_screen` then finds several matches and returns nothing, so `ui_goto` fails. A `{clickable}` mark is kept per screen, so it is learned again under each title |
| M2 | limit | **Only window-opening actions are edges.** Wizard pages (Next/Back in the same window), tabs, panes and views are not screens. A screen's `controls` are just whatever page was seen last |
| M3 | limit | **Transitions have no preconditions.** An edge recorded while a tree item was selected, or a menu item was enabled, is replayed blindly by `goto`. It fails when the state differs (disabled item, nothing selected) |
| M4 | limit | `goto` replays with the session's **current** policy. An edge learned through `keys` under `keyboard` policy fails under `no-input` |
| M5 | limit | Edges whose source is unknown (`keys` with no target) are stored with `from: null`. BFS starts from the open screens, so it never uses them |
| M6 | limit | Data rows (tree/list items, cells, text) are left out on purpose. Data-driven tasks ("open project X") still need a snapshot or `ui_find` |
| M7 | limit | No staleness handling: no app-version tag, no expiry. A wrong selector is only caught when it's used |
| M8 | risk | `ui_explore dialogs=true` and the App Model Survey (`uiagent/explore`, [app-model/survey.md](app-model/survey.md#safety-survey-mode)) decide what is safe by **English names**: the `...` suffix, the `DENY` regex, Cancel/Close/No for dismissal. In a localized UI, or for an item that acts without saying so, something can fire. If dismissal fails, exploration stops, but whatever the item did is already done |
| M9 | risk | **Parked windows may look empty.** UIA probably reports a window moved off every monitor as offscreen. `_learn_screens` skips offscreen windows, `controls_of` skips offscreen controls, and `render` hides offscreen subtrees, so the map and `opened` could get no controls in parked mode. Minimized windows are handled (`snapshot.app_root` clears the flag); parked ones are not. `test_park_…` only checks that actions still work. Untested |
| M10 | risk | The map is rewritten on every `ui_snapshot`. Two servers on the same app don't corrupt it (writes are atomic) but can lose each other's updates |
| M11 | risk | A shared map can leak data: window titles can hold file or project names |

## App Model (Exploration)

Found by the end-to-end Eclipse runs (2026-12-11, `.scratch/semantic-exploration/runs/2026-12-11-ticket02-eclipse-end-to-end.json`).

| # | Kind | Issue |
|---|---|---|
| E1 | limit | **The Required-field probe reads any new text as an error.** Eclipse's informational line under Module name ("module name will be …") was recorded as rejections of `""`, `bad/name?` and `has space`. The card's Rejected column can list values the form accepts ([app-model/survey.md](app-model/survey.md#required-field-probe)) |
| E2 | risk | **One dialog can become two States when its window class changes between visits.** Once on Eclipse, New Project was `SWT_Window0` on first open and `#32770` on a later replay (same title, same controls). The State id starts with the class, so it got two Screen cards, in two areas. Not reproduced in two later runs. Changing the State id would orphan every saved App Model |
| E3 | limit | **Exploration of a ribbon app needs the profile, and the agent needs the Screen cards' constraints** (Excel, 2026-12-15). Excel has no native menu, so the Survey explores only the profile's `main_controls` paths; ribbon tab pages share the window title (one State per tab, told apart by fingerprint); Save As is reached only by F12 or Backstage and is a system dialog the Survey never records; a force-killed Excel shows a Document Recovery pane on the next start, which the Describe call puts on a card. Practice failed until the cards said what does not work: the agent picked the Sort dialog (its lists can't be set without input), typed into the Name Box, and guessed the sort buttons' names, which change with the active cell ([app-model/real-apps.md](app-model/real-apps.md#what-excel-taught-the-crawler-2026-12-15)) |

## Safety

- In plain MCP use only `explore` and the App Model Survey filter destructive commands: `ui_act`, `ui_batch` and
  `ui_goto` do whatever the model asks inside the attached app, with no confirmation step. In a Studio chat on a real
  Project the gate ([app-model/knowledge.md](app-model/knowledge.md#safety-in-a-chat)) asks the user first, but it
  decides by English names, like the Survey.
- A Studio chat's `ui_attach` always uses the app's registered window pattern and process (`UIAGENT_APP_WINDOW` /
  `UIAGENT_APP_PROCESS`), so its agent can't reach another program or another instance of the same one, such as
  the user's own Eclipse beside the playground's. That holds only if the pattern is specific: register a
  playground app with a pattern only its instance matches (`^uia06play - ` for a workspace folder of that name);
  a loose one ("Eclipse") still matches every instance.
- The already-open rule of `ui_attach(launch=…)` reads the program from the command line, also behind `cmd /c start`. What
  a script, a shortcut or another shell starts can't be known: that is a question (`new_instance`). A program that
  starts another one by itself (an updater, a launcher `.exe`) is not recognised. `ui_start` knows the app.
- Studio decides which Project the app has open from window titles (`studio/projects.py` `detect` / `shows`; a
  window's UIA Name or its Win32 caption, since SWT's UIA Name is the product, "Eclipse SDK"). An app
  that never names its Project in a title makes every Project run ask ("may have another Project open") until the user
  answers "It is open, run", unless the App Model's profile has an `open_project` start command or an open-Project
  Capability. A chat counts as a Sandbox only while the app shows the playground Project the same way.
  Document apps whose playground is a folder of files never show it (Excel's title is "Book1 - Excel" or
  "<file name> - Excel", never the folder, checked 2026-12-15). For them the profile's `new_instance` command
  (`["${app_exe}", "/x"]`) lets Studio start a new instance for the playground (a Test run, or a chat on the playground
  with the app not running) and remember it by pid and process start time (`projects.note_started`); while that
  instance runs, `detect` names the playground for it, so its Test runs don't ask and its chats are `sandbox`,
  pinned to that pid (`UIAGENT_APP_PID`). Limits: a workbook the user opens *in that instance* is inside the
  Sandbox too; an instance the user started (or Studio's after it was closed and the pid reused) counts as an
  unknown Project, as before (`ask`, `switch: here`); and the check attaches to the first window matching the app's
  pattern, so with the user's own Excel open beside it the chat may stay in `ask` (the safe side).
- A restart on another Project on the user's desktop waits up to 20 s until the app's processes have ended (`projects.restart`),
  and never ends one by force. An app that keeps a process without a window after its windows closed, or a Store app that
  Windows only suspends, therefore counts as still open: nothing is started, and the user has to end it. Checked 2026-12-17
  with a copy of Notepad++ on a desktop of its own: closed and started again in 0.13-0.24 s; with unsaved text it asked, and
  nothing was started. Not checked on Eclipse or vFlash.
- An engine's own work (an Exploration, a Script run through it) never takes the user's copy of the app or starts it with the
  user's settings unasked ([background.md](background.md#jobs-never-take-the-users-app)). Limits: the app is recognised by
  its process or exe name (by window title only when neither is known), so another program with the same exe name counts as
  the user's copy (the safe side); a copy the user opens *while* a job runs is not checked again; Studio's Run and Test
  buttons count as the user's own request (`use_open`); a chat's agent is not stopped by the rule: it reads the user's copy
  freely and each change there waits for the user's Approval (`ask`), as before; `test` without `--background` runs in what
  is open, as asked. Whether an app's `new_instance` command line keeps off the user's settings is what `profile.json` says, not
  checked: a hand-written profile without a settings switch and without `"shares_user_settings": true` is trusted. Eclipse
  started on a playground (`open_project`, `-data`) still writes to its install's `configuration` folder (recent
  workspaces): the bundled profile does not move it, since real Projects start the same way.
- UI text goes straight into the model's context: document contents, web pages in embedded browsers,
  and file names are all read by the model. Text written to look like instructions (prompt
  injection) can reach it this way.

## Test status (2026-12-11)

- `pytest tests/unit`: 266 pass. `test_stdio_server_process_handshake` fails when the shell can't see
  any desktop windows (`ui_windows` returns `[]`), as in a non-interactive agent shell. It is an
  environment issue, not a protocol bug.
- Integration tests (demo app, Eclipse) need an interactive desktop. They were not re-run for this review.
- Native UIA client returning empty trees (ASSUMPTIONS A9): Exploration works around it with the
  .NET bridge backend (`UIAGENT_BACKEND=bridge`, [app-model/real-apps.md](app-model/real-apps.md#backends)); the Session-based
  MCP tools (`ui_snapshot`, `ui_act` …) still use the native client. On a PC with Bitdefender (seen 2026-12-15),
  the bridge is unavailable. The antivirus deletes `uia_bridge/bridge.exe` and blocks writing that file name, because
  an unsigned exe compiled at runtime by `csc.exe` from PowerShell looks like malware. Until the user adds an
  exclusion for `uiagent\explore\uia_bridge\`, the native client is the only Backend there. Agents on such a PC
  must not try to build the bridge.
- The GUI-map and speed features (`guimap.py`, `ui_map/explore/goto/batch/park`) are **uncommitted**
  in the working tree.
