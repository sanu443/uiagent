# uiagent

Agent-friendly Windows desktop automation, built on **[pywinauto](https://github.com/pywinauto/pywinauto)**
(BSD-3, 6.5k stars) and exposed as an **MCP server** for GitHub Copilot, Claude, Cursor or any other MCP client.

uiagent drives an application through its **UI Automation tree**, the same tree that
Accessibility Insights for Windows, FlaUInspect and Inspect.exe show. It needs:

- **no screenshots** to find, act on or verify anything,
- **no screen coordinates**: the default policy never moves the mouse, never types and never
  changes focus,
- **no admin rights**: `pip install --user`, and the only dependency is pywinauto (with its comtypes and pywin32).

Because elements are found by role, name, AutomationId and label, a recipe works unchanged
on another PC with a different monitor, DPI, window position or taskbar. The app does
not even need to be visible on your screen.

Nothing in uiagent is specific to one application. Eclipse is used as a demanding test
target (SWT, MSAA-proxied toolbars, native menus, wizards), alongside a classic WinForms demo app.

## What pywinauto gives, and what uiagent adds

| From pywinauto | Added by uiagent, for agents |
|---|---|
| Element wrappers and UIA pattern actions (Invoke, Toggle, Value, SelectionItem, ExpandCollapse, Window) | **Compact snapshot**: one indented line per element, unnamed layout panes folded away, truncation always announced. Taken in one cross-process call (CacheRequest): ~0.5 s for a full Eclipse window, vs ~1.5 s for pywinauto's own walk |
| Win32 menu reading (`Menu`, `MenuItem`, WM_INITMENUPOPUP) | **Menus without input**: items fired by *posting* WM_COMMAND, so nothing opens on screen and a modal dialog can't block the caller. UIA alone can't open Eclipse's menu bar without taking the foreground |
| ComboBox / ListBox selection logic | **Stable refs** (`e42`) that survive snapshots, even where providers reuse or re-mint UIA runtime ids |
| Keyboard (`send_keys`), mouse, `set_focus`, app start | **Selectors** that are copied straight from snapshot lines: `window "New" >> button "Finish"` |
| | **Relations**: label of each input, container path, siblings (`describe`) |
| | **Change report** after every action (`+` appeared, `-` gone, `~` changed), at the first visible change or after 2 s without one |
| | **Verification** by reading the tree, polled until the UI settles |
| | **Input policy**: `no-input` (default) / `keyboard` / `mouse` |
| | **Recipes**: record what worked once, replay deterministically with checks |
| | **Helpful errors**: "did you mean" candidates with their selectors |

### Why pywinauto (and not the others)

Checked 2026-12-09 by reading each project's code and trying it on Eclipse:

| Project | Stars | Verdict |
|---|---|---|
| [pywinauto](https://github.com/pywinauto/pywinauto) | 6.5k | **Base.** Python, BSD-3, `pip --user`, UIA and Win32 backends, Win32 menus without input. It has no MCP server or agent-oriented output, and those are what uiagent adds. |
| [CursorTouch/Windows-MCP](https://github.com/CursorTouch/Windows-MCP) | 12.7k | Click/Type resolve a label to **screen coordinates and move the real mouse**. Sends PostHog telemetry by default. Needs Python ≥ 3.14 plus dxcam, Pillow and fastmcp. |
| [vercel-labs/agent-desktop](https://github.com/vercel-labs/agent-desktop) | 28.6k | UIA CLI without input, with MCP; good design. Refuses to open Eclipse's menu bar without input, refs are valid for one snapshot only, output is verbose JSON (~21 KB for Eclipse), Rust (harder to extend here). Good alternative if a single exe is preferred. |
| [microsoft/UFO](https://github.com/microsoft/UFO) | 10.3k | Full agent with its own LLM endpoint/key; screenshot + tree; not a tool for Copilot. |

## Install

```powershell
py -m pip install --user pywinauto
git clone <this repo> C:\tools\uiagent
```

No admin rights are needed. Python 3.10+ is required; it was tested on 3.15.

### Or as a build with no Python

```powershell
.\build-exe.ps1          # once, on a PC with Python and internet: makes dist\uiagent\ (uiagent.exe, uiagent-studio.exe, _internal\)
```

`uiagent-studio.exe` is the same build as a window program: a double-click opens Studio with no console
([docs/release.md](docs/release.md#the-two-exes)). The rest of this section is about `uiagent.exe`.

Copy the folder `dist\uiagent\` anywhere (the exe runs only with its `_internal\` beside it); the target PC needs no Python. It takes the same subcommands as
`py -m uiagent`; with no arguments (or a double-click) it opens Studio (`uiagent.exe studio`, `uiagent.exe run recipe.json`, `uiagent.exe mcp`, …). For an MCP client
use `"command": "C:\\tools\\uiagent.exe", "args": ["mcp"]`. Studio runs Python Scripts through `uiagent.exe run-py`,
so they can import only the standard library and uiagent. A command starts in about 0.3 s ([docs/release.md](docs/release.md#start-time)).
`uiagent.exe --version` prints the commit it was built from.

The newest test build is also on GitHub as one zip, with its agent manual:
`https://github.com/sanu443/uiagent/releases/download/test-latest/uiagent.zip` (download and unpack: AGENT_MANUAL.md, GET IT;
how it is published: [docs/release.md](docs/release.md)).

## Studio: the desktop app

```powershell
py -m uiagent studio
```

Opens uiagent Studio in an app window (Edge or Chrome; installable as a PWA), laid out like ChatGPT: Scripts and
chats in a left sidebar, each Script with a **▶** that runs it in one click with its default values. Add an app by
typing its name (Studio finds the program on the PC); every app's documentation lives in one folder (Settings).
Register the app you want to
automate, chat with **GitHub Copilot** (github.com, Enterprise Cloud and ghe.com hosts) or **Claude Code**
about it in a ChatGPT-like window, and run deterministic **Scripts**: step lists shown as plain-language steps,
run with your values, with one progress line (step details and the generated Python only on click). "New script"
opens a chat: describe the workflow and the agent's answer becomes a Script draft; every change it makes is a
revision you can compare, roll back or Publish. Values are a typed form (text, checkbox, choice, checklist,
path) checked before Run, with named sets of values; Run shows the steps with your values filled in, asks before
steps the App Model marks dangerous, starts the app if needed and keeps a history of runs on the PC. The **Run
view** (app menu, or `#run`) is for people who only run published Scripts. Chats are saved on disk (several per Script) and resume where they
stopped. The sidebar lists the app's Scripts (grouped by area) and its other chats. The
agent works in the app's App Model folder with the uiagent MCP server attached; each chat's **Tools** menu
picks which uiagent tools it may use (read the UI only by default, or also act). Sign-in is done by each CLI
(`copilot login`, `claude auth login`); Studio never stores a token. Details: [docs/studio.md](docs/studio.md).
The same from a terminal, with no window: `py -m uiagent app list`, `engine status`, `provider status`, `settings show`,
`project import`, `explore plan`, `model export`, `author …` ([docs/commands.md](docs/commands.md)).
Everything Studio does is also a route of the engine's local HTTP API, uiagent's public interface: a program calls it
directly, a step in milliseconds (AGENT_MANUAL.md, THE ENGINE, THE CONTRACT, API REFERENCE; [docs/api.md](docs/api.md)).

## Use from GitHub Copilot (VS Code)

`.vscode/mcp.json` in your workspace (a copy is in this repo):

```json
{
  "servers": {
    "uiagent": {
      "type": "stdio",
      "command": "py",
      "args": ["-m", "uiagent", "mcp"],
      "cwd": "C:\\tools\\uiagent"
    }
  }
}
```

Open Copilot Chat in **Agent** mode and ask, for example, "attach to Eclipse and create a Java project called Demo".
Your organisation must allow MCP servers in Copilot (policy "MCP servers in Copilot").

Claude Code: `claude mcp add uiagent -- py -m uiagent mcp` (run from the repo folder).

`uiagent mcp --background` gives the agent the same tools for apps on a hidden desktop, away from your screen, focus and
mouse; `uiagent mcp-config --background` prints that entry ([docs/background.md](docs/background.md)).

## Tools

| Tool | What it does |
|---|---|
| `ui_windows` | list top-level windows |
| `ui_attach` | pick the app (window title regex / process / pid), optionally `launch` it; in a Studio chat, always the chat's app window, and `launch` needs the user's approval of that exact command line. In the background a command line whose program can't be known is a question. An app without an App Model is said in the reply (`app_model`): ask the user whether to explore it first, `explore` = their answer |
| `ui_start` | start a registered app (Studio's, or the workspace's `app.json`) and attach to it, attach only when it runs; started with its profile's own settings (`new_instance`, `${own_settings}`) when it has them; asks first when the app is open on another desktop (`new_instance`); in a Studio chat, always the chat's app. `explore`: as for `ui_attach` |
| `ui_snapshot` | compact outline of all the app's windows and dialogs (`root`, `interactive_only`, `max_nodes`, `max_depth`) |
| `ui_find` | elements matching a selector, each with its stable selector |
| `ui_describe` | relations of one element: path, label, siblings, children, actions, selector |
| `ui_act` | `click`, `set_value`, `select` (with `value` = option text), `check`, `uncheck`, `toggle`, `expand`, `collapse`, `focus`, `scroll_into_view`, `set_range`, `close`, `menu`, `context_menu` (target + `value` = item path: opens its right-click menu by window message, no mouse), `keys`, `type` (under `no-input` posted to the control's window as `WM_CHAR` / `WM_KEYDOWN`: characters, `\n` = Enter, `\t` = Tab, `{F12}`; `keys` single keys only, chords need `keyboard`), `double_click`, `right_click` (always physical mouse input, refused under `no-input`: prefer `click`, which goes through UIA, also for items a person double-clicks such as a start screen's tile, and `context_menu` for right-click menus; a text that reads like a command ("Open ...") may be clickable: `click` then posts a click to its own window, method `message:click`, so check what changed ("message click sent, nothing changed" when it did nothing; a text that reacted is marked `{clickable}` from then on); the tool description and `INSTRUCTIONS` tell the agent so); returns the change report at the first visible change, or after 2 s "no visible change" with the time watched (with `expect`: when the checks hold or their time is up); waits within `timeout` (default 5 s) for a disabled target or native menu item to become enabled; optional `expect`; `changes: false` skips the report and the reads it costs (a ref from the last snapshot is then read alone) |
| `ui_menu` | read a native menu bar or submenu without opening it |
| `ui_wait` / `ui_verify` | wait for / check states by reading the tree |
| `ui_read` | full text of an element |
| `ui_recipe_start` / `ui_recipe_save` / `ui_recipe_run` | record, save and replay (in a Studio chat `ui_recipe_save` takes a file name and saves into the App Model's `recipes/`) |
| `ui_map` | the GUI map: known screens and how to open each; `screen=<name>` lists its controls, with the texts that proved `{clickable}`; `screen="menus"` the menu tree |
| `ui_explore` | fill the map up front (menu tree; `dialogs=true` also opens and cancels `...` dialogs, skipping destructive names); refused on an app without an App Model until the user agreed to explore it |
| `ui_goto` | open a known screen by replaying the shortest learned path; returns its controls (needs approval in a Studio chat on a real Project) |
| `ui_batch` | several steps (recipe format) in one call, one change report. Between two actions it waits for the first visible change, at most 2 s, and says which step showed none |
| `ui_park` | move the app's windows off all monitors (they keep working) or bring them back |
| `ui_capability` | App Model lookup: verified Capabilities (proven step lists with params) for a workflow, or "none" plus the nearest known area |
| `ui_learn` | fill a missing Capability: explore only that branch for the Goal, practise it in the app's Sandbox, save it verified (needs `UIAGENT_AGENT`) |
| `ui_note_screen` | write a Screen card (purpose, fields, constraints, dangerous controls) of a screen the App Model knows; the State becomes `described` |
| `ui_note_capability` | write a Capability (params, steps, postcondition) into the App Model, saved `described` (Practice verifies it) |
| `ui_note_online` | write a web research topic with its sources (URL, date, short facts), all `unverified` |
| `ui_note_project` | write entries of a Project profile (what one Project contains), kept apart from the app's knowledge |
| `ui_log` | the agent's own run notes into the sanitized run log: `plan`, `step`, `finding`, and a final `result` (ok or not, and why); nothing happens in the app |
| `ui_policy` | `no-input` (default), `keyboard`, `mouse` |
| `ui_screenshot` | **last resort**: PNG rendered off-screen (PrintWindow) for controls the tree does not expose |

### A snapshot (Eclipse "New Java Project" wizard, `interactive_only`)

```
[e2] window "New Java Project"
  [e12] edit "Project name:" label="Project name"
  [e14] checkbox "Use default location" {checked}
  [e16] edit "Location:" value="C:\\Users\\me\\eclipse-ws" {disabled}
  [e19] radio "Use an execution environment JRE:" {checked, selected}
  [e20] combobox value="JavaSE-25" {collapsed}
  [e43] checkbox "Create module-info.java file" {checked}
  [e55] button "Finish" {disabled}
  [e56] button "Cancel"
```

After `ui_act set_value edit[label="Project name"] = "Demo"` the reply includes:

```
~ [e12] edit "Project name:"  ->  edit value="Demo" {focused}
~ [e55] button "Finish" {disabled}  ->  button "Finish"
```

### Selectors

Any snapshot line without its `[ref]` is a selector.

| Selector | Matches |
|---|---|
| `button "Finish"` | role + exact name (`&` mnemonics, accelerators and padding ignored) |
| `edit#projectName` | role + AutomationId (may hold `:`; a pseudo right after it ends it: `button#FileTabButton:nth(0)`) |
| `edit[label="Project name"]` | input labelled by that text (relation inferred from the preceding label), written with or without its colon |
| `window "*new* - Notepad++*"` | a window whose title has any text where the `*` are: only in the quoted name of a `window`, and only when a `*` is not just the first character. `window "*new 1"` is the title with the mark of unsaved text, `listitem "All files (*.*)"` and `[name="..."]` are exact |
| `[name*="java"]` `[name^="New"]` `[name$="..."]` `[name~="^src(/main)?$"]` | contains / prefix / suffix / regex, case-insensitive |
| `window "New" >> button "OK"` | descendant |
| `menubar > menuitem "File"` | direct child |
| `treeitem:nth(0)` `:last` `:enabled` `:disabled` `:checked` `:visible` `:expanded` `:selected` | pseudos |

Attributes: `name id class value role help label text title accel`.

### Input policy

| Policy | Allowed | Use |
|---|---|---|
| `no-input` (default) | UIA patterns, window messages | everything that the tree supports; nobody's mouse or focus is touched |
| `keyboard` | + bring window to front, keystrokes | controls without patterns, shortcuts |
| `mouse` | + click at an element's centre (from the tree, never from pixels) | last resort for custom-drawn controls |

Every result says which method was used (`invoke`, `bm_click`, `value`, `toggle`, `native_menu:wm_command`, `wm_char`, `message:click`, `input:keyboard`, ...).

To forbid physical input on a PC, set `UIAGENT_MAX_POLICY` (e.g. `no-input`): `ui_policy` and any action above it
are refused before anything is touched. A value that is none of the three allows only `no-input`. Studio passes it on to each
chat's MCP server. `headless`, the old name of `no-input`, still works everywhere; builds from before the new name ignore
`no-input` in `UIAGENT_MAX_POLICY`, so there keep `headless`.

The file name of a Windows Open or Save As dialog is typed by `set_value` as window messages (method `wm_char`) and read
back: the action fails when the dialog doesn't keep it. `type` there replaces the suggested name in the same way (method
`wm_char:file_name`). `type` on a whole window goes to the control in it that has the
keyboard focus, and is refused when there is none.

A pattern call can still succeed while the app ignores it (Excel's cells take `set_value` but keep their old data): use
`type`, which posts the keystrokes as window messages, and check the value with `expect` ([docs/limitations.md](docs/limitations.md)).

## GUI map: learn an app once

Every window an action opens is recorded per app in `%LOCALAPPDATA%\uiagent\maps\<process>.json`
(screens, their controls as selectors, and which action opened which screen). On the next run the agent
calls `ui_map` and `ui_goto` instead of exploring. Details: [docs/gui-map.md](docs/gui-map.md);
how a request flows through uiagent: [docs/workflow.md](docs/workflow.md).

## App Model: what the app means and which workflows are proven

`uiagent.explore` builds a per-app App Model in `%LOCALAPPDATA%\uiagent\models\<app>\` (or
`UIAGENT_MODEL_DIR`): a Survey of the menus and dialogs (no LLM), Screen cards written by an agent,
measured required fields, and Capabilities verified in a Sandbox. `ui_capability` and `ui_learn` use it;
the `ui_note_*` tools add what an agent learned as structured entries (no file writes). In a Studio chat on a
real Project (`UIAGENT_SAFETY=ask`), `ui_act` / `ui_batch` / `ui_recipe_run` refuse actions that change the app's
state (OK, Finish, Save, Delete, Flash …), and `ui_goto` / `ui_learn` (they act by themselves) are refused, until the
user approves them; `ui_recipe_save` saves only into the App Model's `recipes/`; on the playground Project
(`sandbox`) they run ([docs/app-model/knowledge.md](docs/app-model/knowledge.md)).
Details: [docs/app-model.md](docs/app-model.md); terms: [GLOSSARY.md](GLOSSARY.md).

## Recipes: explore once, replay many times

```json
{
  "name": "Eclipse: create a Java project",
  "params": {"project": "DemoProject"},
  "app": {"window": "Eclipse IDE", "process": "eclipse.exe"},
  "steps": [
    {"do": "menu", "value": "File > New > Java Project"},
    {"do": "wait", "target": "window \"New Java Project\"", "timeout": 20},
    {"do": "set_value", "target": "window \"New Java Project\" >> edit[label=\"Project name\"]", "value": "${project}",
     "expect": [{"target": "window \"New Java Project\" >> button \"Finish\"", "state": "enabled"}]},
    {"do": "click", "target": "window \"New Java Project\" >> button \"Finish\""},
    {"do": "wait", "target": "window \"New Java Project\"", "state": "gone", "timeout": 60},
    {"do": "expect", "checks": [{"target": "tab \"Package Explorer\" >> treeitem \"${project}\""}]}
  ]
}
```

```powershell
py -m uiagent run recipes\eclipse_new_java_project.json --param project=Demo
```

An agent records one with `ui_recipe_start`, works through the task, then calls `ui_recipe_save`.
Only steps that succeeded are recorded, with their stable selectors. More examples are in [recipes/](recipes).

## CLI (for people and scripts)

```powershell
py -m uiagent windows eclipse
py -m uiagent snapshot --window "Eclipse IDE" --interactive
py -m uiagent tree --window "Eclipse IDE" --watch        # every element as JSON, a line per change
py -m uiagent find --window "Eclipse IDE" 'button[name^="Save"]' --json   # --json: as the engine's /api/read routes
py -m uiagent menu --window "Eclipse IDE" "File > New"
py -m uiagent run-script create-a-project.uiagent-script.zip --set Nightly --param project=Demo --json
py -m uiagent test excel/table-and-sort --start --strict --goal "Sort the salary table"
py -m uiagent report
py -m uiagent mcp-config --strict --out uiagent-mcp.json   # copilot -p "..." --additional-mcp-config @uiagent-mcp.json
```

`snapshot` prints an app's accessibility tree in the terminal as an indented outline, one element per line
(role, name, `#AutomationId`, value, states). It only reads, never moves focus or input. Options:
`--interactive` (only controls that act), `--root SELECTOR` (one subtree, e.g. `tab "Package Explorer"`),
`--offscreen` (also elements outside the screen, such as an open menu's flyout), `--max-nodes N` (default 400;
what is cut is announced). Every line without its `[ref]` is a selector for `find` and Scripts.

`tree` prints the same tree for a program instead of a reader: every element as JSON, exactly as UI Automation reports it
(only password values are left out). With `--watch` it prints a line per change, so a second process can witness what a
Script does. Fields: [AGENT_MANUAL.md](AGENT_MANUAL.md), `tree`.

With `--background` the app runs on a hidden desktop, out of your way ([docs/background.md](docs/background.md)).

Every MCP tool is also a command, `uiagent call <tool>`, with the same arguments. The attachment and the refs stay
between commands, in a named session ([docs/terminal.md](docs/terminal.md)):

```powershell
py -m uiagent call ui_attach --window "Eclipse IDE"            # --session NAME for more than one app
py -m uiagent call ui_snapshot --interactive-only
py -m uiagent call ui_act --action click --target e12
py -m uiagent session detach
```

`test` runs one Script without Studio and writes a sanitized run log (paths, user and host names, IPs, IDs and, with
`--strict`, UI text that may be data are replaced); on failure it prints a short failure report that is safe to
read out. `report` rebuilds that report from the newest log. The MCP server writes the same log by default (one
file per server under `%LOCALAPPDATA%\uiagent\logs`, `UIAGENT_LOG=off` to stop it), with the agent's own notes
and verdict from `ui_log`; `mcp-config` gives Copilot CLI that server with strict mode and a redact file
([docs/run-log.md](docs/run-log.md)).

`run-script` runs a Script exported from Studio (one zip) without Studio: `--set NAME` picks one of its Parameter
files, `--param k=v` (repeatable) overrides one value, `--json` prints the step events as JSON lines
([docs/studio.md](docs/studio.md), Export and import).

## Inspectors

Inspectors are for people, to cross-check what the agent sees. uiagent reads the same UI Automation tree itself.

- **Accessibility Insights for Windows** v1.1.2924 (Microsoft, MSI from the
  [GitHub releases](https://github.com/microsoft/accessibility-insights-windows/releases); needs admin to install).
  Use Live Inspect and hover over a control: its Name, ControlType and AutomationId are what selectors use.
- **FlaUInspect** (`winget install FlaUI.FlaUInspect`, or the zip, no install).
- `py -m uiagent snapshot` gives the same information as text.

## Tests

```powershell
py -m pip install --user pytest
py -m pytest tests/unit                         # pure logic + MCP protocol, no GUI
py -m pytest tests/integration/test_demo_app.py # classic WinForms app (ships in tests/fixtures)
py -m pytest tests/integration/test_eclipse.py  # Eclipse IDE; set UIAGENT_ECLIPSE=path\to\eclipse.exe
```

The integration tests assert that the mouse never moves and no step falls back to physical input.

## Limits (be realistic)

- Only what the app exposes to UI Automation is visible. Custom-drawn canvases (e.g. some
  editor surfaces) need `keyboard`/`mouse` policy or the screenshot fallback. Eclipse's
  Java editor and Console are fine: they expose their whole text as a UIA Value, so
  `recipes/eclipse_run_java_class.json` writes code, runs it and reads the output without input.
- Menus read and fired without opening need a native Win32 menu bar (Win32, MFC, WinForms `MainMenu`, SWT/Eclipse).
  Ribbon and owner-drawn menus are reached through their UIA elements instead.
- A snapshot costs about 1 ms per element of the whole app: a window with 5,000 elements takes about 5 s per read
  ([docs/limitations.md](docs/limitations.md)).
- Physical input (keyboard/mouse policy) needs an unlocked session. Pattern calls do not depend on the screen, and `--background` runs work with the session locked (on your own desktop that is untested).
- A non-elevated process cannot automate an elevated (administrator) app.
- Full list of blocking points and GUI-map limits: [docs/limitations.md](docs/limitations.md).
- See [ASSUMPTIONS.md](ASSUMPTIONS.md) for what the design bets on and the evidence.
