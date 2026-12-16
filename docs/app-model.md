# App Model and Exploration

Read this when you work on `uiagent/explore/` or on what uiagent learns about an app. It is the
overview: what Exploration does, its entry point, what it writes to disk, and which focused guide owns
each part. Terms are in [GLOSSARY.md](../GLOSSARY.md); the decisions behind the design are in
[adr/0001-semantic-app-model.md](adr/0001-semantic-app-model.md). The older GUI map
([gui-map.md](gui-map.md)) is separate and unchanged.

## What Exploration does

Exploration learns an app once and writes an **App Model**: a Markdown tree an agent reads top-down
(index → area guide → Screen card → Capability) instead of exploring the app itself. One run goes:

1. **Seed** (optional): the app's docs become an `unverified` index of areas, terms and Goals.
2. **Survey**: a deterministic crawler opens menus, dialogs, tabs, tree pages and wizard pages,
   never pressing anything that could change data, and records States and Transitions in `graph.json`.
   With a **Goal**, Triage prunes Frontier items that can't help before they are clicked.
3. **Probe**: forms are measured: which fields are required, which values are rejected and with what error.
4. **Describe**: with an agent, one LLM call per Episode writes Screen cards and area guides.
5. **Practice**: in a resettable Sandbox, the agent proposes a Capability (replayable steps + a
   postcondition), the Runner executes it, failures go back for a fix; a pass is saved `verified`.
6. **Authoring**: `ui_capability` finds a verified Capability; `ui_learn` explores just the missing
   branch and practises it.

Without an agent, steps 1, 4 and 5 are skipped: the Survey and probe still run.

## Which guide owns what

| Task | Guide | Code |
|---|---|---|
| What the crawler clicks, in which order, what it refuses; Goals and Triage; the Required-field probe | [survey.md](app-model/survey.md) | `crawler.py`, `probe.py` |
| What the LLM is told and writes: docs seed, Episode batching, Screen card and area guide formats | [describe.md](app-model/describe.md) | `seed.py`, `crawler.py` (Episodes), `appmodel.py` |
| Goal → verified Capability: Capability format, Runner, fix loop, Sandboxes | [practice.md](app-model/practice.md) | `practice.py` |
| "Is there a verified Capability?", gap filling, the `ui_capability` / `ui_learn` MCP tools | [authoring.md](app-model/authoring.md) | `lookup.py`, `mcp_server.py` |
| The real LLM: prompts, answer validation, HTTP or `claude` CLI transport, configuration | [agent.md](app-model/agent.md) | `llm.py`, `config.py`, `agent.py` |
| Running on a real app: Backends (pywinauto, .NET bridge), profiles, what Eclipse taught the crawler | [real-apps.md](app-model/real-apps.md) | `backend.py`, `bridge.py`, `profiles/` |
| "Explore this app first?": when it is asked, what the answers do, what an agent may explore | [explore-first.md](app-model/explore-first.md) | `first.py` |
| Sharing an App Model: export to one zip with the app version, import merged by Knowledge status | [exchange.md](app-model/exchange.md) | `exchange.py` |
| Knowledge from outside Exploration: web research into `online/`, the agent's `ui_note_*` entries (Screen cards, Capabilities, online notes, Project profiles), the safety gate of a chat acting on the live app | [knowledge.md](app-model/knowledge.md) | `online.py`, `research.py`, `knowledge.py`, `project_explore.py`, `gate.py` |

## Entry point

```python
from uiagent.explore import explore, Budget
report = explore("eclipse", backend, agent=None, budget=Budget(actions=60, depth=3, seconds=600),
                 models=None, profile=None, goal=None)   # also folder=, skip=, progress= (below)
```

| Argument | Meaning |
|---|---|
| `backend` | the injected UIA access (see [real-apps.md](app-model/real-apps.md#backends)) |
| `agent` | the injected LLM interface; `None` = Survey only, no LLM |
| `budget` | `actions` (Frontier actions; replays and dismissals don't count), `depth` (nested windows), `seconds`, `episode_actions`, `episodes` / `episode_chains` ([describe.md](app-model/describe.md#episodes-and-describe)) |
| `models` | folder holding every app's App Model. Default `%LOCALAPPDATA%\uiagent\models`, or `UIAGENT_MODEL_DIR` |
| `profile` | dict or path; default `<app model>/profile.json`. See [real-apps.md](app-model/real-apps.md#profile) |
| `folder` | the App Model folder itself (Studio keeps one per app) instead of `models/<app>` |
| `skip` | words: Frontier items whose label or window title contains one are pruned unclicked (`reason: "skip list: <word>"`), a focused Exploration's skip list |
| `progress` | `callback(event)` after each Frontier action (`actions`, `budget`, `states`, `label`, `seconds`); returning `"stop"` ends the run with `stopped: "cancelled"` (Studio's job line and Stop) |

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
  online/                  web research: index.md → topics/<topic>.md → sources/<id>.md, rendered from
                           knowledge.json `online` (app-model/knowledge.md)
  projects/<p>/profile.json  a Project profile (the agent's ui_note_project entries and Studio's read-only
                             Project Exploration) → profile.md
  scripts/<id>/script.json   Scripts (step lists) from Studio (docs/studio.md); older hand-written ones are
                             scripts/<group>/<name>.py. Never rendered or rewritten by explore()
```

The stores are `graph.json`, `knowledge.json` and `capabilities/`. The `.md` pages are views,
re-rendered on every save (`AppModel.render`); never edit them by hand. Pages link by stable name
(State name = title slug + fingerprint, Transition name = `<from title> › <action>`), never by
copying steps. Nothing stores pixel positions. The index never lists controls or selectors (a
unit test checks this).

### graph.json

- `app_version`: the app's file version on the latest run (`backend.app_version()`); an export records it.
- `states[sid]`: `title`, `cls`, `controls` (role, label, actions), `status`, `via` (Transition ids
  that first led here from the main window), `dialog` (State the window opened in), `depth`,
  `fields` (measured by the probe). `sid` = window class + hash of the controls' roles and stable
  names (`backend.fingerprint`): values, enabled flags and numeric AutomationIds are left out, so the
  same dialog is the same State on every visit.
- `transitions[]`: `id`, `from`, `action`, `outcome` (`opened`, `changed_state`, `changed`,
  `no_change`, `closed`, `system_dialog`), `to`, `status`, `secs`, `count`.
- `frontier[id]`: `state`, `kind`, `label`, `depth`, `status`, `outcome`, `rank`, and for pruned
  items `reason` and `goal`.

## Tests

The test map for every part (each guide names its own files too).

The seam is `explore()` with a fake backend: `tests/unit/fakeapp.py` (`FakeApp`) serves windows built
with `fakes.tree`, applies scripted rules (`opens`, `page`, `enables`), logs every action and keeps a
virtual clock. Tests read the App Model from `tmp_path`.

- `tests/unit/test_explore_survey.py`: graph and routing-only index, same State despite new numeric
  ids, second run continues, each budget limit.
- Same file, ticket 03 section: deny list and never-press list (asserted on the fake's action log),
  system file dialog closed untouched, stuck dialog stops the run, "Loading…" never recorded.
- Same file, ticket 04 section: wizard pages joined by Next, preference tree pages, tabs, menus before
  inputs/Next, unreached items stay `unknown`.
- Same file, real-app lessons: look-alike wizards told apart by title, data lists pruned, decoration and
  drop-shadow windows dropped, a refusing input ends only that form's probe (`test_explore_probe.py`),
  a snapshot missing the main window is retried.
- `tests/unit/test_explore_describe.py` (stub agent `stubagent.py`): one Describe call per Episode,
  input shape, Episode cap, cards and area guides, prose kept out of the graph, unknown States ignored,
  the three `episodes` batchings and the `chains` default, known areas in the input, area names differing
  only in case kept as one area.
- `tests/unit/test_explore_seed.py`: docs read (HTML stripped), index gains areas/terms/Goals marked
  `unverified`, area stubs, re-seed keeps observed items, malformed answer not written.
- `tests/unit/test_explore_probe.py`: field that enables Next is required, rejected value with error
  text, no gate pressed and the form cancelled, measured flags kept apart from prose, works with no agent,
  still runs after the action budget ran out.
- `tests/unit/test_explore_triage.py`: no Triage without a Goal, one call per new Frontier, skipped branch
  never clicked and listed as pruned in the area guide, rank order, a later Goal reopens a pruned item.
- `tests/unit/test_explore_practice.py`: refuses without a Sandbox, verified after reset, fixed from the
  change report on retry, retry limit keeps it unverified with the last failure, linked by name from the
  area guide and cards, Sandbox from the profile, malformed fix reported, deny-listed step refused,
  `WorkspaceSandbox` (fresh template copy, backend re-attached, user's own instance never stopped),
  a Capability's area spelled another way lands in the cards' area.
- `tests/unit/test_explore_lookup.py`: none + nearest area, gap exploration touches only the gap's
  branch and writes back a verified Capability, repeated lookup explores nothing, `ui_capability` tool,
  one shared word is no match, nearest area is the best-matching one.
- `tests/integration/test_explore_eclipse.py` (`UIAGENT_EXPLORE=1`, bridge backend): a Survey of Eclipse
  records New Java Project, New Java Class and Preferences, fires nothing denied, leaves no dialog open.
  With `UIAGENT_AGENT` set too, `test_goal_create_java_project_becomes_a_verified_capability` runs Survey +
  Goal + Practice in the scratch-workspace Sandbox (~11 min): verified Capability with a `treeitem`
  postcondition, pruned items never fired, no system dialog entered, not stuck, template unchanged.
- `tests/unit/test_command_explore_first.py`, `test_mcp_explore_first.py`: "explore this app first?" at the commands and for an
  agent ([explore-first.md](app-model/explore-first.md)).
- `tests/unit/test_explore_exchange.py`: export → import round trip, merge never downgrades, `online/` and
  profile, unsafe zip paths refused ([exchange.md](app-model/exchange.md#tests)).
- `tests/unit/test_explore_knowledge.py`: `ui_note_*` entries appear in the Markdown tree with their Knowledge status,
  an unknown screen refused; outside a Sandbox a state-changing action is refused until approved (once), a Screen
  card's danger entry counts, `ui_goto` / `ui_learn` wait for approval, a Sandbox acts freely; no general file write ([knowledge.md](app-model/knowledge.md)).
- `tests/unit/test_playground_dangers.py`: in a Sandbox a dangerous action still asks (a device word in a control or
  menu entry, the profile's `deny`, a Screen card's danger, a batch step's `danger`); OK/Save/Apply stay free.
- `tests/unit/test_explore_online.py`: online research merged on import, the better-known item kept.
- `tests/unit/test_explore_llm.py` (fake transport, no network): fenced JSON parsed, malformed answer retried
  once then `AgentError`, transport failure is an `AgentError`, HTTP request shape and usage sum, CLI JSON
  result and error, transport chosen from the environment.
