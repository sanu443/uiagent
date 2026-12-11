# Knowledge: seed, Episodes and Describe

Part of the [App Model guide](../app-model.md). Read it to change what the LLM is told and what it writes into the App Model: the docs seed, Episode batching, Screen cards and area guides.

- **Code:** `uiagent/explore/seed.py` (`seed`), `Crawler.on_episode` / `end_chain` in `crawler.py`, `AppModel.apply_describe` and the renderers in `appmodel.py`, validators in `agent.py`.
- **Called by:** `explore()` (with an `agent`); `seed()` directly.
- **Checks:** `tests/unit/test_explore_describe.py`, `test_explore_seed.py` (stub agent `stubagent.py`).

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

Why `chains` is the default: [ADR 0001](../adr/0001-semantic-app-model.md#episode-size-ticket-14). The
report records the mode as `episodes`.

At the end of an Episode, `Crawler.on_episode` makes **one** `agent.describe` call, only if the
Episode shows a State that is still `seen`. Its input (`agent.py` documents every call type):

```json
{"app": "eclipse",
 "areas": [{"name": "New Java Project wizard", "about": "To create a new Java project"}],
 "states": {"<sid>": {"title": "New Java Project", "controls": [{"role": "edit", "label": "Project name", "actions": ["set_value"]}]}},
 "steps": [{"state": "<sid>", "title": "Eclipse SDK", "action": "menu File > New > Java Project...", "change": "opened window 'New Java Project'", "to": "<sid>"}]}
```

Each State's controls appear once; steps carry only action + change, never trees. `areas` lists the
areas known so far (seeded or described, `AppModel.known_areas`); the prompt tells the agent to reuse
one of those names when a screen belongs to it. The answer is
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

One per area named by the seed or by Describe (`Unsorted` collects the rest). A name that differs from a
known one only in case or punctuation (same page slug) is the known area (`AppModel.area_name`, used
for cards, area summaries and Capabilities), so two spellings never overwrite one page. When to open it, a
summary, its Screens (link + purpose + status), its Capabilities (link + status) and its Frontier
(`unknown` and `pruned` items, with reason and Goal).
