# Knowledge from outside Exploration: online research, the agent's notes, safety in a chat

Part of the [App Model guide](../app-model.md). Read it to change what the web research writes, what an agent
in a chat may write into the App Model (`ui_note_*`), or what it may press on the live app.

- **Code:** `uiagent/explore/online.py` (store + `online/` pages), `uiagent/explore/research.py` (web search),
  `uiagent/explore/knowledge.py` (the writers), `uiagent/explore/gate.py` (safety), `Server.call` / `Server._guard`
  in `uiagent/mcp_server.py`.
- **Called by:** Studio (`studio/jobs.py` runs the research of a new app; `studio/approvals.py` starts each chat's
  MCP server with its App Model folder and safety mode, and shows approval requests: [studio.md](../studio.md#the-agent-acting-in-a-chat)).
- **Checks:** `tests/unit/test_explore_knowledge.py`, `tests/unit/test_explore_online.py`,
  `tests/unit/test_studio_research.py`, `tests/unit/test_studio_approvals.py`.

## Online research

`research(folder, app, web_search)` asks `web_search(app)` (default `cli_search`: `claude -p` with only WebSearch
and WebFetch, else `copilot -p` with web fetch; prompt `research.SYSTEM`) for
`{purpose, topics: [{name, summary, sources: [{url, title, date, facts}]}]}` and merges it with `online.add`:

- stored in knowledge.json `online`: `topics {name: {summary, sources: [ids], status}}`, `sources {id: {url, title,
  date, retrieved, facts: [{text, status}], status}}`; every item `unverified`; an item already observed (higher
  status) keeps its text;
- short notes only: summary ≤ 600 characters, ≤ 12 facts of ≤ 240 characters per source, ≤ 8 sources per topic,
  ≤ 15 topics; any other field of the answer (page text, HTML) is dropped; only http(s) URLs;
- rendered as `online/index.md` (topics, one line each) → `online/topics/<topic>.md` (summary, its sources) →
  `online/sources/<id>.md` (URL, date, facts with their status); the app index links `online/index.md`; the
  purpose is taken when the App Model has none (`purpose_from: online`);
- an App Model import merges topics and sources by Knowledge status like the other items ([exchange.md](exchange.md)).

## The knowledge writer tools

The agent writes what it learned as **structured entries**; the store owns the layout and the pages are re-rendered
(`AppModel.save`), so the result looks like Exploration's. The agent never passes a path.

| Tool | Writer | Writes | Knowledge status |
|---|---|---|---|
| `ui_note_screen` | `note_screen` | the Screen card (purpose, area, fields, constraints, danger) of a State the crawler recorded, found by title, card name or id; an unknown screen is refused | State → `described` |
| `ui_note_capability` | `note_capability` | `capabilities/<slug>.json` (validated like an Agent's proposal, `source: chat`); a verified Capability is never overwritten | `described` (Practice verifies) |
| `ui_note_online` | `note_online` | one topic with its sources (as above) | `unverified` |
| `ui_note_project` | `note_project` | `projects/<project>/profile.json` entries `{name: {kind, value, meaning}}`, rendered to `profile.md`, listed in the app index under "Project profiles"; kept apart from the app's knowledge | `seen` (a cache: Scripts read live values) |

A Project profile is also written by Studio's read-only **Project Exploration** (`explore/project_explore.py`:
`explore_project` reads the list-like controls the app shows through `ReadOnly`, a Backend that refuses every
action; `knowledge.save_explored` stores them with `"by": "exploration"` and their `source` selector, replacing the
last Exploration's entries and keeping the agent's; it never creates an App Model). `read_items` is the live read
Studio's form uses for a Parameter's `source` ([studio.md](../studio.md#projects)).

Which App Model: `UIAGENT_APP_MODEL` (Studio sets it per chat), else the attached app's (`models_dir()/<app>`).
No general file write: names become slugs inside the App Model; in a Studio chat `ui_recipe_save` writes only
under the App Model's `recipes/`.

## Safety in a chat

`UIAGENT_SAFETY` (set by Studio) turns on `Gate` for `ui_act`, `ui_batch`, `ui_recipe_run`, `ui_goto` and
`ui_learn`; plain MCP use (no variable) is unchanged. `ui_goto` (replays recorded clicks and menu entries) and
`ui_learn` (explores and practises) act by themselves, so in `ask` every call of them is a state change (gate
actions `goto` / `learn`). `ui_menu`, `ui_map`, `ui_park` (moves windows only) and `ui_explore` (menu tree; with
`dialogs=true` it opens and cancels dialogs under the Survey's rules) are not gated.

- `sandbox` (a playground Project): every action runs, except a **dangerous** one (`Gate.dangerous`), which asks as in
  `ask`: a control or menu entry named with a device word (`crawler.DEVICE`: flash, program, download, upload, erase,
  write, burn, unlock, calibrate), matching the app profile's `deny` (`profile.json` in the App Model folder, the same
  key Exploration reads), listed by a Screen card's `danger`, or a `ui_batch` / recipe step that carries `danger`. The
  playground copies the Project, not the device the app writes to (vFlash flashes a real ECU from a copied
  `.vflashpack`): http-api ticket 12. Tests: `tests/unit/test_playground_dangers.py`.
- `ask` (a real Project): an action that **changes state** is refused with "needs the user's approval" and a request
  is written to `UIAGENT_APPROVALS/<id>.json` (`pending`). The id hashes tool, action, control and value, so the
  same action finds the same request. Studio shows it; `decide(folder, id, approve)` records `approved` or `denied`.
  An approved request lets that action run once: `Gate.check` returns its id and the MCP server `spend`s it
  (`used`) only after the call ran. A call that failed before pressing anything (`LookupError`: not attached, no
  such control; `PermissionError`, which includes `actions.PolicyRefused`: refused by the input policy or this PC's
  cap; a malformed selector, `SelectorError`) keeps it, and a `ui_batch` checks every step first, so a batch with one step
  still waiting spends none. A denied one is refused with "the user said no". With `UIAGENT_APPROVAL_WAIT` (a
  Studio chat sets it: [conversations.md](../conversations.md#a-turn-belongs-to-the-engine)) `check` doesn't refuse
  at once but waits that many seconds for the answer (`Gate._await`): approved runs, denied refuses, no answer marks
  the request `expired` and refuses. `decide` refuses a request that is already `used` or `expired`.
- Changes state: a menu entry or a pressed control (click, toggle, check …) whose name matches the Survey's deny
  or never-press lists (`crawler.DENY`, `NEVER_IN_SURVEY`: OK, Finish, Apply, Save, Delete, Run …) or `gate.EXTRA`
  (flash, erase, download, write, deploy …); everything dangerous (above); `keys` with Enter,
  Ctrl, Alt or Delete; `type` with a line break. Typing into a field, select, expand, close and every read tool
  never do.
- A ref target (`e42`) is resolved to its name through the live tree; a selector's control name is its last quoted
  string.
