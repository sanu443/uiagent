# App Model and Exploration

Read this when you work on `uiagent/explore/` or on what uiagent learns about an app. Terms are in
[GLOSSARY.md](../GLOSSARY.md); the decisions behind the design are in
[adr/0001-semantic-app-model.md](adr/0001-semantic-app-model.md). The older GUI map
([gui-map.md](gui-map.md)) is separate and unchanged.

## Entry point

```python
from uiagent.explore import explore, Budget
report = explore("eclipse", backend, agent=None, budget=Budget(actions=60, depth=3, seconds=600),
                 models=None, profile=None, goal=None)
```

| Argument | Meaning |
|---|---|
| `backend` | the injected UIA access (see [Backends](#backends)) |
| `agent` | the injected LLM interface; `None` = Survey only, no LLM |
| `budget` | `actions` (Frontier actions; replays and dismissals don't count), `depth` (nested windows), `seconds`, `episode_actions` |
| `models` | folder holding every app's App Model. Default `%LOCALAPPDATA%\uiagent\models`, or `UIAGENT_MODEL_DIR` |
| `profile` | dict or path; default `<app model>/profile.json`. See [Profile](#profile) |

A second run on the same app loads the App Model and continues: Frontier items already `seen` and
known Transitions are not fired again. The run report (`states_found`, `new_states`, `transitions`,
`actions`, `replays`, `skipped`, `stopped`, `stuck`, `frontier_left`, `elapsed_s`) is returned and
saved under `runs/`.

## Layout on disk

```
<models>/<app>/
  index.md                 app index: purpose, areas (routing table), terms, Goals. Routes only
  areas/<area>.md          area guide: its Screen cards, Capabilities, Frontier with status
  screens/<state>.md       Screen card of one State
  capabilities/<name>.json Capability, machine-readable
  graph.json               structural graph: States, Transitions, Frontier, stuck. Crawler-written only
  knowledge.json           agent-written meaning: purpose, areas, terms, Goals, cards
  profile.json             optional, hand-written: deny/allow, inputs, Sandbox
  runs/<time>.json         run reports
```

The stores are `graph.json`, `knowledge.json` and `capabilities/`. The `.md` pages are views,
re-rendered on every save (`AppModel.render`); never edit them by hand. Pages link by stable name
(State name = title slug + fingerprint, Transition name = `<from title> › <action>`), never by
copying steps. Nothing stores pixel positions. The index never lists controls or selectors (a
unit test checks this).

### graph.json

- `states[sid]`: `title`, `cls`, `controls` (role, label, actions), `status`, `via` (Transition ids
  that first led here from the main window), `dialog` (State the window opened in), `depth`,
  `fields` (measured by the probe). `sid` = window class + hash of the controls' roles and stable
  names (`backend.fingerprint`): values, enabled flags and numeric AutomationIds are left out, so the
  same dialog is the same State on every visit.
- `transitions[]`: `id`, `from`, `action`, `outcome` (`opened`, `changed_state`, `changed`,
  `no_change`, `closed`, `system_dialog`), `to`, `status`, `secs`, `count`.
- `frontier[id]`: `state`, `kind`, `label`, `depth`, `status`, `outcome`, `rank`, and for pruned
  items `reason` and `goal`.

## Backends

`explore/backend.py` defines the `Backend` protocol: `snapshot()` (synthetic root whose children are
the top-level windows), `menu_items(window)`, `invoke_menu(window, path)`, `act(node, action, value)`
(`invoke`, `select`, `toggle`, `expand`, `set_value`, `close`), `app_version()`, `now()`, `sleep()`.

| Backend | Use |
|---|---|
| `PywinautoBackend(pid)` | native UIA client; broken on PCs hit by A9 |

## The Survey (crawler)

`explore/crawler.py`, class `Crawler`. No LLM. It keeps a Frontier and repeatedly takes the next
`unknown` item:

1. **Reach** the item's State: use the open window when it already shows it, else dismiss back to the
   main window and replay the State's `via` Transitions.
2. **Act** on it, then **observe**: poll snapshots until the tree differs (or `wait` passes), then
   **settle**: snapshot until two in a row agree and no window shows "Loading…"/"Please wait".
3. **Record** the outcome: a new window becomes a State (and its controls new Frontier items), a
   changed page becomes a State in the same dialog, otherwise the change (enabled flags, texts) is
   noted on the Transition.

### Frontier and exploration order

Items come from the main window's native menu (leaves ending in `...`, plus the profile's
`extra_menu`) and from each recorded dialog State. The next item is the lowest
`(kind priority, Triage rank, discovery order)`, so the cheap and safe information comes first:

| Priority | Kind | Action | Item id (dedup) |
|---|---|---|---|
| 0 | `menu` | fire the menu path from the main window | `menu|<path>` |
| 1 | `tab`, `page` (tree item with SelectionItem) | select: read-only view change | `<dialog State>|tab|<label>`, one per dialog |
| 2 | `button` ending in `...` | invoke: opens a nested dialog (depth + 1) | `<State>|button|<label>` |
| 3 | `input` (edit/combobox with Value) | set the profile's value for that window, else `uiagent1` | `<State>|input|<label>` |
| 4 | `next` | invoke Next; if it is disabled, fill the page's empty inputs first, else record `needs input` | `<State>|next|<label>` |

So every menu dialog is recorded before any input or Next is touched (a unit test checks the action
log). A Next that changes the page gives a new State of the same dialog; its `via` holds the input
steps that enabled it, so it can be replayed. A tab or tree page State's `via` is the dialog's own
`via` plus the select. The deny list applies only to items that trigger something (`menu`, `button`,
`next`): selecting a "Builders" tab is safe.

Status of an item: `unknown` until tried, then `seen` with an `outcome`; deny-listed items are
`pruned`. The run ends when no `unknown` item is left, or a budget is hit (`stopped: "budget:
actions"` / `"budget: time"`). Items deeper than `budget.depth`, and items the budget didn't reach,
stay `unknown` in the Frontier for a later run.

### Safety (Survey mode)

Constants at the top of `crawler.py`; extend them per app with the [profile](#profile).

| Rail | Rule |
|---|---|
| Deny list `DENY` | Items whose label or menu path matches (delete, remove, exit, restart, install, update, run, build, commit, save, apply, finish, import, export, rename, refactor …) are recorded `pruned` (`reason: deny list`), listed in the report's `skipped`, and never fired. `Crawler.act` refuses them a second time |
| Never press `NEVER_IN_SURVEY` | OK, Finish, Apply, Apply and Close, Yes, Save, Done, Create are never invoked. A dialog is dismissed by Cancel, Close or No, else by the window's own close action (an information box with only OK is closed that way) |
| System dialogs | Window class `#32770` or a title in `SYSTEM_TITLES` (Open, Save As, Browse For Folder, Print, Font, Color …): closed by the window's close action, nothing inside is touched, no State is recorded, the report lists it under `skipped` |
| Stuck dialog | If Cancel/Close and then the window's close leave it open for `settle` seconds, the run **stops** (`stopped: "stuck dialog: …"`, `stuck` in the report and graph) and fires nothing more, not even Cancel elsewhere |
| Settle | A State is recorded only after two equal snapshots in a row and no "Loading…" text: transient screens never become States |

The filters match **English** labels (see [limitations.md](limitations.md#gui-map), M8).

## Profile

| Key | Effect |
|---|---|
| `deny` | extra regex added to the deny list |
| `allow` | regex that overrides the deny list (e.g. `File > Import\.\.\.`) |
| `extra_menu` | menu paths to explore even without `...` |
| `inputs` | `[{"window": regex, "values": {field: value}}]` used when the Survey fills inputs |
| `system_windows` | extra regex of window titles to treat as system dialogs |
| `max_tree_pages` | tree pages per dialog (default 12) |

## Tests

The seam is `explore()` with a fake backend: `tests/unit/fakeapp.py` (`FakeApp`) serves windows built
with `fakes.tree`, applies scripted rules (`opens`, `page`, `enables`), logs every action and keeps a
virtual clock. Tests read the App Model from `tmp_path`.

- `tests/unit/test_explore_survey.py`: graph and routing-only index, same State despite new numeric
  ids, second run continues, each budget limit.
- Same file, ticket 03 section: deny list and never-press list (asserted on the fake's action log),
  system file dialog closed untouched, stuck dialog stops the run, "Loading…" never recorded.
- Same file, ticket 04 section: wizard pages joined by Next, preference tree pages, tabs, menus before
  inputs/Next, unreached items stay `unknown`.
