# GUI map ("button tree")

Read this when you work on `ui_map`, `ui_explore`, `ui_goto`, `ui_batch` or `ui_park`, or on how
uiagent remembers an app between runs. Code: `uiagent/guimap.py` (the data) and the GUI-map
section of `uiagent/session.py` (how it is filled and used).

## Why it exists

Without it, the agent rediscovers the UI every run: snapshot, read, act, snapshot again, one model
turn per step. The map stores what was seen once, so the next run can open a known dialog and see its
controls in one call.

## What it stores

One JSON file per process name: `%LOCALAPPDATA%\uiagent\maps\<process>.json`, or `UIAGENT_MAP_DIR`.
Set `UIAGENT_LEARN=0` to turn learning off. The file holds selectors and menu paths, never pixel
positions, so you can share it across PCs.

```json
{
 "app": "eclipse.exe",
 "screens": {
  "Eclipse SDK":      {"seen": 12, "main": true,  "controls": [{"selector": "button \"Save\"", "actions": ["invoke"]}], "updated": "…"},
  "New Java Project": {"seen": 3,  "main": false, "controls": [{"selector": "edit[label=\"Project name\"]", "actions": ["value"]}]}
 },
 "transitions": [
  {"from": "Eclipse SDK", "to": "New Java Project", "step": {"do": "menu", "value": "File > New > Java Project"}, "count": 3, "secs": 1.2}
 ],
 "menus": "File\n  New  >\n …",
 "no_dialog": ["Help > Tips..."]
}
```

- **Screen** = a top-level window (main window or dialog), keyed by its UIA name, or its caption
  if it has no name (`screen_name`).
- **Controls** (`controls_of`): interactive, on-screen, named or AutomationId'd elements of that window,
  each with a stable selector. Left out: data rows (tree/list items, cells, text), title-bar buttons,
  nested dialogs. At most 200. The controls list is **replaced** each time the screen is seen.
- **Clickable** (`"clickable": [{"selector": "text#openProject", "by": "message", "since": "2026-12-17"}]` on a screen, kept
  when the screen is seen again): a Disguised control, such as a text, whose message click (`message:click`) changed something.
  Every read of a Session marks it (`GuiMap.mark_clickable` sets `Node.clickable`), so snapshots, `ui_find`, `ui_describe` and
  `ui_map(screen=…)` show `{clickable}`. It is a hint for the agent only: the role, the actions and the change report stay as they are, and
  Surveys and the Frontier read the app without a Session, so they never see it. A selector that finds several controls now marks none.
- **Transition** = a directed edge: an action (`menu`, `click`, `select`, `keys` …) done in screen A
  opened screen B. Repeats add to `count`.
- **menus** = the whole native menu tree as rendered text, read without opening anything.
  `no_dialog` = menu items that opened nothing during exploration (skipped next time).

## How it fills up

| Trigger | Code | Records |
|---|---|---|
| Any `ui_snapshot` | `Session._learn_screens` | every visible or minimized top-level window as a screen. `main` = it has a menu bar, or it is the only window |
| Any action that opens a window | `Session._after_action` | the new screen, plus a transition from the window of the target (or the menu's window) |
| A message click that changed something | `Session._learn_clickable` | the clicked control under `clickable` of its screen. Not with `changes=false`, when nobody looked |
| `ui_explore` | `Session.explore` | current screens + the menu tree. With `dialogs=true`: each enabled menu leaf ending in `...` is fired, the dialog it opens is recorded, then dismissed |

Exploration safety (`explore`, `_dismiss`):
- Only items ending in `...` (the Windows convention for "opens a dialog") are fired.
- Paths matching `Session.DENY` (delete, exit, run, save, build, commit, install …) are skipped and
  listed in `skipped`. `include=` is a regex that narrows the run further. `limit` (default 25) caps it.
- Incremental: menu paths already known as transitions, or listed in `no_dialog`, are not fired again.
- Dismissal clicks Cancel, then Close, then No. It clicks OK only when OK is the only button. If none
  of those exists it closes the window. If the dialog is still open after 5 s, exploration **stops**
  so nothing else changes by accident.

## How it is used

| Tool | Session method | Does |
|---|---|---|
| `ui_map` | `gui_map()` → `GuiMap.overview` | every known screen and how to open it |
| `ui_map(screen=…)` | `GuiMap.screen_text` | that screen's controls as selectors; `screen="menus"` gives the menu tree |
| `ui_goto(screen)` | `goto` → `GuiMap.path_to` | BFS from the screens open now to the target over transitions, then replays each step with `act` and waits for the window. Returns the target's controls |
| `ui_batch(steps)` | `batch` → `recipe.run` | several steps in one call, recipe step format. Returns one combined change report and any `opened` windows |
| `ui_park(on)` | `park`, `_park_one` | moves the app's windows (and dialogs it opens later) to the right of the virtual screen, so it never covers the user's work. `on=false` restores the remembered positions |

Screen names match exactly first, then case-insensitively, then by substring, but only when exactly
one screen matches (`find_screen`).

## Tests

- `tests/unit/test_guimap.py`: controls exclude data rows, BFS paths, reload, broken file is not fatal,
  diff ignores keybinding suffixes.
- `tests/unit/test_remember_clickable.py`: what is marked `{clickable}` and what isn't, a senseless or read-only map;
  `tests/integration/test_disguised_click.py`: the same on the demo app, in a new session too.
- `tests/integration/test_demo_app.py` (speed features section): opened dialog is learned and `goto`
  replays it; `explore` maps menus and dialogs without side effects; `batch`; `park`.

Known weak spots of the map (dynamic titles, wizard pages, preconditions, parked windows) are in
[limitations.md](limitations.md#gui-map-button-tree).
