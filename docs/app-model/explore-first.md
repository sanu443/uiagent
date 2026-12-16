# "Explore this app first?"

Part of the [App Model guide](../app-model.md). Read it to change when uiagent asks this question, what the answers do, or
what an agent may explore.

- **Code:** `uiagent/explore/first.py` is the one place that decides. Its docstring lists what counts as having an App Model,
  which commands and tools start work (so are asked), what is never asked, and where the answers are kept.
- **Called by:** `commands/explore.py` (`first`, `ask_first`, `first_option`: `chat new`, `author new`, `call ui_start`;
  `explore first` shows and changes the answer), `mcp_server.py` (`ui_start`, `ui_attach`; `ui_explore` and `ui_learn` are
  refused before a yes), `studio/relay.py` (`ask_before_start`: a session's `start` is 409 `explore_first` until the body
  says `explore`), `studio/jobs.py` (`GET` / `POST .../explore-first`), `studio/store.py` (a chat's system prompt).
- **Checks:** `tests/unit/test_command_explore_first.py`, `tests/unit/test_mcp_explore_first.py`,
  `tests/integration/test_explore_first_background.py` (a real Claude chat after "no").

## At a command

The question comes before anything is done. A person at the terminal types y or n. With `--json`, or when stdin or stderr is
not a terminal, it is exit 2 with `--explore or --no-explore` as the answer.

| Answer | Now | Next time |
|---|---|---|
| yes, `--explore` | the plan of a general Exploration, exit 0; the command itself did nothing | exit 2: exploring is still to be done, or `--no-explore` |
| no, `--no-explore` | the command goes on | it goes on |

A yes never runs an Exploration: that still takes `explore start`. `call ui_start --explore` on an app that only the
workspace knows registers it in Studio first, with the same id, because the engine plans and explores.

## For an agent on MCP

Nothing is held back except exploring. The reply of `ui_start` and `ui_attach` carries `app_model`: ask the user, and after
the answer call the tool again with `explore=true` or `false`. `ui_start(explore=true)` starts nothing, since the Exploration
starts the app itself; the agent shows the plan (the command to run, or in a Studio chat a `uiagent-explore` block). An
agent could set `explore` without asking, as it could `new_instance`; its texts forbid it and nothing can prove it.

`registered.attached` finds the app of a window the agent picked: the chat's app, else a registered app with that process and
title, else a record made from the process name, so programs nobody registered are asked about and remembered too.

## After a "no"

The chat's agent is told to work out the steps on the live app, to check every result in the UI tree and to write the Script
only from actions that worked. The draft then runs with no LLM like any other.
