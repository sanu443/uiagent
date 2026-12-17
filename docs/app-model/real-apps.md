# Running on real apps: Backends, profiles, lessons

Part of the [App Model guide](../app-model.md). Read it to run Exploration on a real app, add a Backend, write a profile, or see what Eclipse taught the crawler.

- **Code:** `uiagent/explore/backend.py` (`Backend`, `PywinautoBackend`, `flatten`, `fingerprint`), `uiagent/explore/bridge.py` + `uia_bridge/` (`BridgeBackend`), `profiles/*.json`, `load_profile` in `__init__.py`.
- **Called by:** `explore()`, `practice()`, `config.make_backend`.
- **Checks:** `tests/integration/test_explore_eclipse.py` (`UIAGENT_EXPLORE=1`); ASSUMPTIONS A9, A12, A14.

## Backends

`explore/backend.py` defines the `Backend` protocol: `snapshot()` (synthetic root whose children are
the top-level windows), `menu_items(window)`, optionally `window_list()` / `has_menu(hwnd)` / `answering()` / `window_enabled(hwnd)` (told without a read), optionally `click(node, shown)`
(a Script's click: also a message click, answers the method, calls `shown()` when it had to show the window first), `invoke_menu(window, path)`, `act(node, action, value)`
(`invoke`, `select`, `toggle`, `expand`, `set_value`, `close`), `app_version()`, `now()`, `sleep()`.

| Backend | Use |
|---|---|
| `PywinautoBackend(pid)` | native UIA client; broken on PCs hit by A9 |
| `BridgeBackend(pid)` (`explore/bridge.py`) | managed UIA client in a small .NET process (`explore/uia_bridge/bridge.cs`, one JSON line per command). Built with the .NET Framework's own `csc.exe` on first use (`uia_bridge/build.ps1`; no install, no Python package). Menus still use the Win32 HMENU. The A9 workaround |

`explore/config.py` picks one for the MCP tools: `UIAGENT_BACKEND=pywinauto` (default) or `bridge`. Real
backends pass their tree through `backend.flatten`: owned dialogs become top-level windows (once each,
by handle) and decoration windows (untitled, nothing to act on: tooltips; or a `*WindowShadow*` class, whatever UIA nests in it) are dropped.

## Profile

| Key | Effect |
|---|---|
| `deny` | extra regex added to the deny list |
| `allow` | regex that overrides the deny list (e.g. `File > Import\.\.\.`) |
| `extra_menu` | menu paths to explore even without `...` |
| `main_controls` | paths of main-window controls to explore when the app has no native menu (a ribbon): `"Data"`, `"Data > Sort..."`. Each part is a control name: a tab is selected, an expandable control expanded, the last part invoked ([survey.md](survey.md#frontier-and-exploration-order)) |
| `inputs` | `[{"window": regex, "values": {field: value}}]` used when the Survey fills inputs |
| `system_windows` | extra regex of window titles to treat as system dialogs |
| `max_tree_pages` | tree pages per dialog (default 12) |
| `sandbox` | how to reset the app to a throwaway state; required by Practice ([practice.md](practice.md#sandbox-in-the-profile)) |
| `probe_values` | values the Required-field probe tries per field (default `bad/name?`, `has space`) |

## What Excel taught the crawler (2026-12-15)

Excel has no native menu bar, so the Frontier was empty: the profile's `main_controls`
paths (`workspace/apps/excel/profile.json`) give it ribbon tabs and dialog launchers instead.
A ribbon tab that a path selects becomes its own State (a main-window page; the tab-page States
share the window title). Office draws dialog bodies (Sort, Create Table) in a child `NetUIHWND`
window, so `own_controls` now skips only nested *top-level* windows. The Sandbox restarts Excel
with `/x /p <workspace> <workspace>\salaries.xlsx` and waits for `ready: "#A1"`. Run: 6 States
(main, Insert and Data tab pages, Create Table, Sort, Sort Options), 10 actions, 2 Describe calls,
77k tokens, 481 s. Practice then verified `sort-salary-largest-first` (select the Salary cell, Data tab,
`button#SortDescendingExcel`) on its first attempt (18k tokens, 33 s), but only after three facts went on the
Screen cards as constraints (the Sort dialog's lists can't be set without input; a cell is made active by
`select dataitem#C2`, not by typing into the Name Box; the sort buttons change name with the cell type, so
target their AutomationId). Before that, four Practice runs of 3 attempts each failed on exactly those
(about 32k tokens each). Limits: `docs/limitations.md` (M8, E3).

## What real apps taught the crawler (Eclipse, 2026-12-11)

- **State key includes the title's stable part** (`backend.title_key`: text after ` for `, ` - `, `:`
  and digits dropped), so look-alike wizards (Import, Export, New) are different States while
  "Properties for A" and "Properties for B" stay one.
- **System dialogs** are recognised by title or by a `#32770` window hosting the shell file view;
  Eclipse's own dialogs are `#32770` too.
- **Data trees are not pages**: after two selects in a row change nothing in one dialog's tree (or tab
  strip), its other items are pruned (`reason: a data list, not pages…`). The item already selected
  when the dialog opened is recorded `seen` without a click.
- Tabs, pages and inputs get `READ_WAIT` (1.5 s) to show a change; menus, buttons and Next get `wait` (3 s).
- A filter box can refuse a typed value (no ValuePattern): the probe of that form ends and is listed in
  `skipped`; the run goes on. A snapshot can miss the main window for a moment: `Crawler.main_now`
  retries, then stops the run.
- A wizard's "Browse..." opens the OS folder picker under an Eclipse title ("Folder Selection"); the
  profile denies `Browse...` and lists that title as a system window.
- An agent-written postcondition that only sees the dialog close also passes on Cancel: `check_capability`
  requires one `exists` target (the result itself).
- Measured cost and results: ASSUMPTIONS A14. The Eclipse profile is `profiles/eclipse.json`.
- End to end (ticket 13, real agent through the CLI): Survey + Goal "create a Java project" (25 actions,
  13 States, 12 Triage calls pruning 82 items, 11 Describe calls, 233k tokens, 538 s), then Practice in
  the Sandbox verified `create-java-project` on the first attempt (21k tokens). Report and Capability:
  `.scratch/semantic-exploration/runs/2026-12-11-*`.
- End to end with the docs seed (script-authoring ticket 02, three runs): seed from 8 JDT getting-started
  pages, then the same Goal run; `create-java-project` verified on the first attempt each time, 12 Screen
  cards, 0 agent errors, 117–135k tokens and 7–8 min per run. It surfaced three bugs, now fixed (areas
  not reused from the seed, area names differing in case, the probe skipped after an action-budget stop),
  and two open points (docs/limitations.md E1, E2). Report:
  `.scratch/semantic-exploration/runs/2026-12-11-ticket02-eclipse-end-to-end.json`.
