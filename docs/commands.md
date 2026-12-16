# The commands and the engine behind them

Read this before changing or adding a command group of `uiagent/commands/`, or `uiagent/studio/engine.py` and `client.py`. The
commands are a convenience over the engine's HTTP API, which is the public interface ([adr/0005](adr/0005-http-api-is-the-public-interface.md));
its contract (errors, questions, streams, adding a route) is in [api.md](api.md).
`uiagent call` and `session` need no engine: [terminal.md](terminal.md). `test`, `report` and `mcp-config`: [run-log.md](run-log.md).

## The engine

The engine is Studio's server as a process (`studio/engine.py`): one per data folder, held by a lock. Commands use
the running one, else start `uiagent studio --auto` (no window, outlives the command, output in `engine.log`) on port
8770 (`UIAGENT_STUDIO_PORT`), or a free port when that is taken; `engine.json` says where. Opening Studio while an
engine runs only opens a window on it, unless that engine is on the hidden desktop, where the user would not see what it
starts: an idle one is ended and Studio takes its place, one in use is left alone and Studio says how to end it (exit 1;
`server._replace`). A page that is on such an engine all the same asks about `already_open` like the commands, and
`/api/pick` is refused there. The page holds `/api/engine` open as an EventSource, so the engine knows
how many windows use it: `engine stop` asks first (exit 2, `--force`) while there is one, or when the user started
this Studio. `--url` / `UIAGENT_STUDIO_URL` names another server; such an address is never started.

## The commands

They are `uiagent <group> <command>`, one module per group in `uiagent/commands/`. Every command with its options
and exit codes is in [AGENT_MANUAL.md](../AGENT_MANUAL.md) (COMMAND REFERENCE, checked against the code by
`tests/unit/test_manual.py`); this guide says how they work.

All of them (and `author`) take `--json` and exit with 0 done, 1 failed (also wrong usage), 2 a question to answer,
naming the flag that answers it (every 409 question of the API, [api.md](api.md#questions)). A token comes from stdin, a hidden prompt or a named environment variable, never an
argument. The sign-in console opens on the user's desktop (`providers.start_console`) wherever the engine runs. Copilot is
connected with `provider connect copilot` (a device flow held by the engine): [copilot-connect.md](copilot-connect.md).

`script` and `params` name the app and the Script in every call, as `chat` does ([conversations.md](conversations.md)).
`script save` needs no LLM: the JSON is the step list that `script show --out` writes, and each save is a revision. `params`
refuses a name that the Script doesn't have (the API drops it) and stores each value as its kind holds it; `--default` is the
scope's own default, `--default-here` this PC's choice, which wins.

`operator run` is a normal run, never a Test run (that is `script test-run`). It prints each step as its event comes and
turns Studio's refusals into an answer: 400 `errors` → exit 1 with one line per Parameter; 409 `danger` → `--confirm`;
409 `project_open` → the `--switch` that can work. Names that are no Parameter are refused here (`params.typed`), since the
API drops them. `operator run` and `python run` take `--background` (`commands.run_in_background`): they need the engine
on the hidden desktop, and end by naming the apps that stay open there ([background.md](background.md)).

## Adding a command

The interface is described in `uiagent/commands/__init__.py`. Add `commands/<group>.py` with
`register(group)`; nothing else lists it. Call the server with a literal template
(`ctx.api.get("/api/apps/{}/projects", app)`). Test it through `tests/unit/commandline.py` (`Cli`). Its section in the manual's COMMAND REFERENCE comes in the same change;
`tests/unit/test_manual.py` fails until it is there ([manual.md](manual.md)).

## Commands and routes

A command is a convenience over the API, so a route needs no command ([adr/0005](adr/0005-http-api-is-the-public-interface.md)):
what keeps the interface complete is that every route is in the manual's API REFERENCE
(`tests/unit/test_api_reference.py`, [api.md](api.md#tests)). Add a command when a terminal user needs the step.
