# The Survey: crawler, safety, Triage, probe

Part of the [App Model guide](../app-model.md). Read it to change what the crawler clicks, in which order, what it refuses, how a Goal prunes the Frontier, or how form fields are measured.

- **Code:** `uiagent/explore/crawler.py` (`Crawler`, `Budget`, `DENY`, `NEVER_IN_SURVEY`, system dialogs), `uiagent/explore/probe.py` (`Probe`).
- **Called by:** `explore()` in `uiagent/explore/__init__.py`; `fill_gap` (scoped run).
- **Checks:** `tests/unit/test_explore_survey.py`, `test_explore_triage.py`, `test_explore_probe.py` (fake app `fakeapp.py`).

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
`extra_menu`), from the profile's `main_controls` paths (apps without a native menu, e.g. a ribbon)
and from each recorded dialog State. The next item is the lowest
`(kind priority, Triage rank, discovery order)`, so the cheap and safe information comes first:

| Priority | Kind | Action | Item id (dedup) |
|---|---|---|---|
| 0 | `menu` | fire the menu path from the main window | `menu\|<path>` |
| 0 | `control` | follow a `main_controls` path in the main window (`Crawler.fire_path`: select tabs, expand, invoke the last part); a main-window page it shows (a ribbon tab) becomes a State | `control\|<path>` |
| 1 | `tab`, `page` (tree item with SelectionItem) | select: read-only view change | `<dialog State>\|tab\|<label>`, one per dialog |
| 2 | `button` ending in `...` | invoke: opens a nested dialog (depth + 1) | `<State>\|button\|<label>` |
| 3 | `input` (edit/combobox with Value) | set the profile's value for that window, else `uiagent1` | `<State>\|input\|<label>` |
| 4 | `next` | invoke Next; if it is disabled, fill the page's empty inputs first, else record `needs input` | `<State>\|next\|<label>` |

So every menu dialog is recorded before any input or Next is touched (a unit test checks the action
log). A Next that changes the page gives a new State of the same dialog; its `via` holds the input
steps that enabled it, so it can be replayed. A tab or tree page State's `via` is the dialog's own
`via` plus the select. The deny list applies only to items that trigger something (`menu`, `button`,
`next`): selecting a "Builders" tab is safe.

A menu item that is gone (an App Model from another app version) or disabled by now is recorded `seen` with the reason,
and the Survey goes on.

Status of an item: `unknown` until tried, then `seen` with an `outcome`; deny-listed items are
`pruned`. The run ends when no `unknown` item is left, or a budget is hit (`stopped: "budget:
actions"` / `"budget: time"`). Items deeper than `budget.depth`, and items the budget didn't reach,
stay `unknown` in the Frontier for a later run.

### Safety (Survey mode)

Constants at the top of `crawler.py`; extend them per app with the [profile](real-apps.md#profile).

| Rail | Rule |
|---|---|
| Deny list `DENY` | Items whose label or menu path matches (delete, remove, exit, restart, install, update, run, build, commit, save, apply, finish, import, export, rename, refactor …) are recorded `pruned` (`reason: deny list`), listed in the report's `skipped`, and never fired. `Crawler.act` refuses them a second time |
| Never press `NEVER_IN_SURVEY` | OK, Finish, Apply, Apply and Close, Yes, Save, Done, Create are never invoked. A dialog is dismissed by Cancel, Close or No, else by the window's own close action (an information box with only OK is closed that way) |
| System dialogs | Window class `#32770` or a title in `SYSTEM_TITLES` (Open, Save As, Browse For Folder, Print, Font, Color …): closed by the window's close action, nothing inside is touched, no State is recorded, the report lists it under `skipped` |
| Stuck dialog | If Cancel/Close and then the window's close leave it open for `settle` seconds, the run **stops** (`stopped: "stuck dialog: …"`, `stuck` in the report and graph) and fires nothing more, not even Cancel elsewhere |
| Settle | A State is recorded only after two equal snapshots in a row and no "Loading…" text: transient screens never become States |

The filters match **English** labels (see [limitations.md](../limitations.md#gui-map-button-tree), M8).

## Goals and Triage

`explore(..., goal="project management: create/remove projects", agent=agent)`. Without a Goal (or
without an agent) the Survey behaves as above.

- Before each pick, `Crawler.triage_new` collects the Frontier items that appeared since the last
  call (status `unknown`, not yet triaged for this Goal) and makes **one** `agent.triage(goal, items)`
  call. Items are one-line labels: `menu File > New > Java Project...`, `page Languages in Preferences`.
- The answer's `rank` sets each item's `rank` (order within its kind priority); each `skip` becomes
  `status: pruned` with `reason` and `goal`. Pruned items are never clicked; they appear in their area
  guide's Frontier as `` `pruned` (reason; Goal: …) ``. A malformed answer is reported in
  `agent_errors` and the items keep discovery order.
- A run with a **different** Goal reopens items pruned by another Goal (`reopen_pruned`), so they are
  triaged again and may be explored. Deny-listed items stay pruned.
- Report: `triage_calls`, `items_pruned`.

## Required-field probe

`explore/probe.py`, run by the crawler after the Frontier loop (`explore(..., probe=True)`, the
default), also when the loop ended on the action budget (it counts Frontier actions only) but not after
a time-budget or stuck stop, for every form State not probed yet: a State with value inputs and a **gate** button (Next,
Finish, OK, Create, Save, Apply, Done). Works with or without an agent.

1. Reach the State fresh (dismiss, replay `via`), fill every empty input with its profile value or
   `uiagent1`: the all-filled reference (gates' enabled flags, texts on the page).
2. For each field: clear it → `required` = a gate that was enabled is now disabled; a new text is
   recorded as the error for the empty value. Then set each of `probe_values` (profile, default
   `bad/name?`, `has space`): a new text or a closed gate → `rejected` with the error text, else
   `accepted`. Restore the field.
3. Dismiss with Cancel. **No gate is ever pressed.**

Results go to `graph.json` → `states[sid].fields[<label>]` = `{"required", "source": "measured",
"accepted", "rejected": [{"value", "error"}]}` (crawler-side, apart from agent prose).
`required: null` means even the all-filled form kept every gate disabled. The Screen card's Fields
table shows these next to the agent's meanings. Report: `forms_probed`, `probe_actions`.
