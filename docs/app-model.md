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
| `BridgeBackend(pid)` (`explore/bridge.py`) | managed UIA client in a small .NET process (`explore/uia_bridge/bridge.cs`, one JSON line per command). Built with the .NET Framework's own `csc.exe` on first use (`uia_bridge/build.ps1`; no install, no Python package). Menus still use the Win32 HMENU. The A9 workaround |

`explore/config.py` picks one for the MCP tools: `UIAGENT_BACKEND=pywinauto` (default) or `bridge`. Real
backends pass their tree through `backend.flatten`: owned dialogs become top-level windows (once each,
by handle) and decoration windows (untitled, nothing to act on: tooltips; or a `*WindowShadow*` class, whatever UIA nests in it) are dropped.

## Knowledge seed (docs → index)

```python
from uiagent.explore import seed
seed("eclipse", r"C:\docs\eclipse-help", agent, models=None)   # a file or a folder
```

`explore/seed.py` reads `.md`, `.txt`, `.rst`, `.html`/`.htm` files (tags stripped, at most 60 000
characters) and makes one `agent.seed` call. The answer (purpose, areas with "open when the task
is …", app terms, candidate Goals) is checked and merged into `knowledge.json`; every item from docs
gets status **`unverified`**: documentation, not observed behaviour. An empty area guide is
rendered for each area. Re-seeding only adds: purpose is kept if already set, an observed area
keeps its status and summary (it only gains a missing `open_when`), observed terms keep their text,
and cards and the graph are untouched. A malformed answer is returned in the report's `error` and
nothing is written.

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
| 0 | `menu` | fire the menu path from the main window | `menu\|<path>` |
| 1 | `tab`, `page` (tree item with SelectionItem) | select: read-only view change | `<dialog State>\|tab\|<label>`, one per dialog |
| 2 | `button` ending in `...` | invoke: opens a nested dialog (depth + 1) | `<State>\|button\|<label>` |
| 3 | `input` (edit/combobox with Value) | set the profile's value for that window, else `uiagent1` | `<State>\|input\|<label>` |
| 4 | `next` | invoke Next; if it is disabled, fill the page's empty inputs first, else record `needs input` | `<State>\|next\|<label>` |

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
default) for every form State not probed yet: a State with value inputs and a **gate** button (Next,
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

## Episodes and Describe

With an `agent`, the crawler groups its steps into **Episodes**: from the moment a dialog opens (or
is reached again by replay) until everything is dismissed back to the main window. An Episode longer
than `budget.episode_actions` is split; the next part starts with the current State's controls.

How many chains go into one Describe call is `Budget.episodes` (`Crawler.end_chain` decides at each
return to the main window):

| `episodes` | One call per | Measured on Eclipse (40 actions) |
|---|---|---|
| `chains` (default) | `episode_chains` (3) dialog chains | 12 calls, 92k tokens |
| `chain` | dialog chain | 29 calls, 177k tokens, longest cards |
| `actions` | `episode_actions` steps, chain ends ignored | 2 calls, 38k tokens, thinnest cards |

Why `chains` is the default: [ADR 0001](adr/0001-semantic-app-model.md#episode-size-ticket-14). The
report records the mode as `episodes`.

At the end of an Episode, `Crawler.on_episode` makes **one** `agent.describe` call, only if the
Episode shows a State that is still `seen`. Its input (`agent.py` documents every call type):

```json
{"app": "eclipse",
 "states": {"<sid>": {"title": "New Java Project", "controls": [{"role": "edit", "label": "Project name", "actions": ["set_value"]}]}},
 "steps": [{"state": "<sid>", "title": "Eclipse SDK", "action": "menu File > New > Java Project...", "change": "opened window 'New Java Project'", "to": "<sid>"}]}
```

Each State's controls appear once; steps carry only action + change, never trees. The answer is
checked (`agent.check_describe`); a malformed answer goes to the report's `agent_errors` and nothing
is written. `AppModel.apply_describe` keeps only cards for States the Episode showed, writes them to
`knowledge.json`, and moves those States `seen → described`. Prose never enters `graph.json`.
The report adds `describe_calls`, `states_described` and `tokens` (as the agent reports them).

### Screen card (`screens/<state>.md`)

Rendered from `knowledge.cards[sid]` (purpose, area, field meanings, constraints, danger) and from
the graph (title, status, `via`, measured `fields`):

- header: link to its area guide, the State id in `graph.json`, its status;
- **Purpose**;
- **How to reach it**: the `via` Transitions by name (`` `Eclipse SDK › menu File > New > Java Project...` ``);
- **Fields** table: meaning (agent) next to required / accepted / rejected (measured by the probe);
- **Constraints**, **Dangerous controls**, **Capabilities using it** (links by name).

### Area guide (`areas/<area>.md`)

One per area named by the seed or by Describe (`Unsorted` collects the rest): when to open it, a
summary, its Screens (link + purpose + status), its Capabilities (link + status) and its Frontier
(`unknown` and `pruned` items, with reason and Goal).

## Practice: verified Capabilities

```python
from uiagent.explore import practice
report = practice("eclipse", backend, agent, "create a Java project", sandbox=None, retries=2)
```

`explore/practice.py`. **Refuses to run** (`PracticeRefused`) without a Sandbox: pass any object with
`reset()`, or declare one in the profile (`CommandSandbox`).

1. `agent.propose_capability(goal, context)`: `context` = every State (title, purpose, controls,
   measured fields, how to reach it by Transition name) and the verified Capabilities.
2. Each attempt: `sandbox.reset()`, then the `Runner` executes the steps (params substituted from each
   param's `example`) and checks the postcondition by polling the tree. Practice is the only mode that
   may press OK/Finish/Apply; every other deny-listed menu path or button (the Survey's `DENY` plus the
   profile's `deny`) is refused as a failed step, so it goes to the fix loop and never runs.
3. Pass → `status: verified`, `verified_on: {app_version, date}`. Fail → the failure (`step`,
   `error`, `change`: windows opened/closed and what changed in the rest, plus the windows open now)
   goes to `agent.fix_capability`, up to `retries` times. Out of retries, or a malformed fix
   (`agent_error` in the report) → saved with `status: described` and `last_failure`.
4. The Capability records the States it went through (`screens`); its area is the agent's, else the
   first touched card's. The area guide and those Screen cards link it by name. A verified Goal gets
   `status: verified` and the Capability's name in the index.

Report: `capabilities_verified`, `attempts`, `tokens`, `capability`, `status`, `last_failure`.

### Capability format (`capabilities/<name>.json`)

`name`, `goal`, `area`, `params` (`{name: {example, description}}`), `preconditions` (text),
`steps` (recipe step format: `menu` with `value`, `click`, `set_value`, `select`, `toggle`, `check`,
`uncheck`, `expand`, `close`, `wait` with `state` exists/gone and `timeout`; targets are uiagent
selectors), `postcondition` (`[{target, state}]`), `status`, `verified_on`, `screens`, `attempts`,
`last_failure`. `agent.check_capability` validates the shape before anything runs.

### Sandbox in the profile

```json
{"sandbox": {"reset": ["powershell", "-File", "reset-workspace.ps1"], "start": ["eclipse.exe", "-data", "C:\\scratch\\ws"], "wait": 20}}
```

`reset` runs to completion, `start` is launched, then `wait` seconds pass (`CommandSandbox`).

For apps that keep their state in a workspace folder, name it instead (`WorkspaceSandbox`):

```json
{"sandbox": {"workspace": "%LOCALAPPDATA%\\uiagent\\sandbox\\eclipse-ws",
             "template": "%LOCALAPPDATA%\\uiagent\\sandbox\\eclipse-template",
             "restart": ["${app_exe}", "-data", "${workspace}", "-nosplash"], "wait": 120, "settle": 15}}
```

Each reset stops the process the backend is attached to, replaces `workspace` with a copy of
`template` (or an empty folder), runs `restart` (`${app_exe}` = the stopped app's exe, `%VARS%`
expanded), calls `backend.attach(new_pid)`, and waits for a window with a menu bar plus `settle`
seconds. A workspace less than three folders deep, or the home folder, is refused (`PracticeRefused`).
The attached app is stopped only if its command line names the sandbox workspace: an instance the user
started on their own workspace is refused (`PracticeRefused`), never killed. So `ui_learn` needs the
app started on the sandbox workspace, or no app attached.
`make_sandbox(spec, backend)` picks the class. The Eclipse template is a workspace with Welcome closed and
Package Explorer open, saved by File > Exit, so a new project shows up as a `treeitem` to check.

## Authoring: lookup and gap exploration

`explore/lookup.py`.

- `lookup(app, query)` answers from the App Model only: verified Capabilities whose name/Goal cover at
  least two thirds of the query's words (one shared word is no match; best first, with `params`, `file`, `verified_on`), or `found: []` plus
  `nearest` = the State/area whose title, purpose or area name best matches.
- `fill_gap(app, query, backend, agent, sandbox=…)` does nothing if lookup finds one (`explored:
  False`, no app action, no agent call). Otherwise it runs `explore(goal=query, scope=…)` limited to
  the nearest area's branch (items of States in that area or in the nearest State's dialog; other
  Frontier items stay untouched), then `practice(query)`. The Capability is written back, so the
  next lookup finds it.

MCP tools (`mcp_server.py`, next to the GUI map tools): `ui_capability(query)` → lookup on the
attached app (`Session.app_name()`: process name without `.exe`); `ui_learn(goal, actions)` →
`fill_gap` with the configured backend and agent (`explore/config.py`: `UIAGENT_BACKEND`,
`UIAGENT_AGENT`) and the profile's Sandbox.

### What real apps taught the crawler (Eclipse, 2026-12-11)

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

## Real agent

`uiagent/explore/llm.py` is the Agent that runs outside tests. `LlmAgent(transport)` answers every call
type of the `Agent` protocol (Seed, Triage, Describe, Propose/Fix Capability) with one prompt each, asking
for a single JSON object. The reply is parsed (code fences and prose around it are tolerated) and checked
by the matching `check_*` in `agent.py`. A malformed answer is retried once with the validation error; a
second failure, a refusal or a transport error raises `AgentError`. Callers report it (`agent_errors` in
the Survey report, `error` in the seed report, `agent_error` in the Practice report) and write nothing.
Every answer carries `tokens`, summed over its attempts, which the run reports add up.

Configuration (environment, read by `config.make_agent()` → `llm.agent_from_env()`):

| Variable | Values |
|---|---|
| `UIAGENT_AGENT` | `none` or unset (no agent: Survey and probe only), `http`, `cli`, `auto` (HTTP when a key is set, else the CLI) |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN` | credentials for `http` (key as `x-api-key`, token as a bearer token) |
| `UIAGENT_MODEL` | model id; default `claude-opus-5-5` for HTTP, the CLI's own default for `cli` |
| `UIAGENT_EFFORT` | `low` … `max` for HTTP (`output_config.effort`); unset = the model's default |

Transports: `HttpTransport` POSTs to `/v1/messages` with urllib (API version `2026-10-21`, server-side
refusal fallback on); `CliTransport` runs `claude -p --output-format json --tools "" --no-session-persistence
--system-prompt …` with the prompt on stdin, so it uses whatever login the CLI has. Text from the app (titles,
labels) goes into the prompt as data; the system prompt tells the model not to follow it. Why these two:
[ADR 0001](adr/0001-semantic-app-model.md#agent-transport-ticket-12).

Manual smoke run (2026-12-11, CLI transport): one Triage of three Eclipse menu items for the Goal "create a
Java project" ranked `File > New > Java Project` and skipped About and Preferences with reasons, in 5.9 s and
8,850 tokens (most of them the CLI's own system prompt, cached). To repeat it:

    py -c "from uiagent.explore.llm import agent_from_env; print(agent_from_env('cli').triage('create a Java project', [{'id':'m1','label':'menu File > New > Java Project'},{'id':'m2','label':'menu Help > About Eclipse IDE'}]))"

## Profile

| Key | Effect |
|---|---|
| `deny` | extra regex added to the deny list |
| `allow` | regex that overrides the deny list (e.g. `File > Import\.\.\.`) |
| `extra_menu` | menu paths to explore even without `...` |
| `inputs` | `[{"window": regex, "values": {field: value}}]` used when the Survey fills inputs |
| `system_windows` | extra regex of window titles to treat as system dialogs |
| `max_tree_pages` | tree pages per dialog (default 12) |
| `sandbox` | how to reset the app to a throwaway state; required by Practice ([above](#sandbox-in-the-profile)) |
| `probe_values` | values the Required-field probe tries per field (default `bad/name?`, `has space`) |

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
- `tests/unit/test_explore_describe.py` (stub agent `stubagent.py`): one Describe call per Episode,
  input shape, Episode cap, cards and area guides, prose kept out of the graph, unknown States ignored,
  the three `episodes` batchings and the `chains` default.
- `tests/unit/test_explore_seed.py`: docs read (HTML stripped), index gains areas/terms/Goals marked
  `unverified`, area stubs, re-seed keeps observed items, malformed answer not written.
- `tests/unit/test_explore_probe.py`: field that enables Next is required, rejected value with error
  text, no gate pressed and the form cancelled, measured flags kept apart from prose, works with no agent.
- `tests/unit/test_explore_triage.py`: no Triage without a Goal, one call per new Frontier, skipped branch
  never clicked and listed as pruned in the area guide, rank order, a later Goal reopens a pruned item.
- `tests/unit/test_explore_practice.py`: refuses without a Sandbox, verified after reset, fixed from the
  change report on retry, retry limit keeps it unverified with the last failure, linked by name from the
  area guide and cards, Sandbox from the profile, malformed fix reported, deny-listed step refused,
  `WorkspaceSandbox` (fresh template copy, backend re-attached, user's own instance never stopped).
- `tests/unit/test_explore_lookup.py`: none + nearest area, gap exploration touches only the gap's
  branch and writes back a verified Capability, repeated lookup explores nothing, `ui_capability` tool,
  one shared word is no match, nearest area is the best-matching one.
- `tests/integration/test_explore_eclipse.py` (`UIAGENT_EXPLORE=1`, bridge backend): a Survey of Eclipse
  records New Java Project, New Java Class and Preferences, fires nothing denied, leaves no dialog open.
  With `UIAGENT_AGENT` set too, `test_goal_create_java_project_becomes_a_verified_capability` runs Survey +
  Goal + Practice in the scratch-workspace Sandbox (~11 min): verified Capability with a `treeitem`
  postcondition, pruned items never fired, no system dialog entered, not stuck, template unchanged.
- `tests/unit/test_explore_llm.py` (fake transport, no network): fenced JSON parsed, malformed answer retried
  once then `AgentError`, transport failure is an `AgentError`, HTTP request shape and usage sum, CLI JSON
  result and error, transport chosen from the environment.
