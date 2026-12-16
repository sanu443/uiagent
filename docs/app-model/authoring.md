# Authoring: Capability lookup, gap filling, MCP tools

Part of the [App Model guide](../app-model.md). Read it to change how an authoring agent asks for a Capability (`ui_capability`) or fills a missing one (`ui_learn`).

- **Code:** `uiagent/explore/lookup.py` (`lookup`, `nearest`, `fill_gap`), the `ui_capability` / `ui_learn` branches of `Server.call` in `uiagent/mcp_server.py`, `Session.app_name()`.
- **Called by:** MCP clients through `mcp_server.py`; Studio.
- **Checks:** `tests/unit/test_explore_lookup.py`.

## Authoring: lookup and gap exploration

`explore/lookup.py`.

- `lookup(app, query)` (`folder`: a registered app's own App Model, which the MCP tools pass) answers from the App Model only: verified Capabilities whose name/Goal cover at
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
