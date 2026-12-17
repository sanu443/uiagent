# Driving an app from the terminal: `uiagent call` and sessions

Read this before changing `uiagent call`, `uiagent session` or the session process. The code is `uiagent/sessions.py`
(its docstring is the interface), `uiagent/commands/call.py` and `uiagent/commands/session.py`. How an agent uses the
commands is in [AGENT_MANUAL.md](../AGENT_MANUAL.md), CALL. The engine's routes `/api/sessions` use the same sessions
([sessions-api.md](sessions-api.md)).

## How it works

`uiagent call <tool>` is generated from `mcp_server.TOOLS`: the subcommand is the tool's name, each property of its
schema is an option (`max_nodes` → `--max-nodes`; arrays and objects take JSON), and the reply is the tool's MCP result.
A new tool or argument needs nothing here. `--args` gives all arguments as JSON, `@FILE` or stdin, because PowerShell
mangles quotes.

The first `ui_attach` or `ui_start` starts a session: a detached `uiagent session serve` process (`background.detach`) on the user's
desktop or, with `--background`, the hidden one. It holds one MCP `Server`, so the attachment, the refs, the recording,
the input policy and the run log last between commands. It does one call at a time, in order. `ui_windows` and the
`ui_note_*` tools also work without a session, inside the command itself.

What a call takes from its command: the working folder (relative paths) and `UIAGENT_MAX_POLICY`; the lower of the
command's and the session's cap holds. The engine passes its HTTP client's instead (`caller` of `sessions.call`).
A message to the session is `{op, ...}`; `sessions.OPS` says what each `op` does (`call`: an MCP tool; `read` and
`tree_changed`: the engine's read routes, [sessions-api.md](sessions-api.md#reads-and-the-tree)). Everything else (`UIAGENT_LOG`, `UIAGENT_AGENT`, ...) is the environment of the
`ui_attach` that started the session.

## Exit codes

0 done. 1 the tool failed, a check does not hold (`"ok": false` in the result, which is still printed; a failed
`ui_recipe_run`), wrong arguments, or there is no such session. 2 a question: `ui_attach --launch` or `ui_start` in the background while that
program is open on another desktop (the rule of [background.md](background.md)), answered by `--new-instance`; or
`ui_start` of an app without an App Model, answered by `--explore` / `--no-explore` before a session starts
([explore-first.md](app-model/explore-first.md)).

## How a session ends

- Its app closed: noticed within a second (`TICK`), also when no command comes.
- No command for `--idle` minutes (default 120), `session detach`, or its record was deleted.
- Its first `ui_attach` or `ui_start` failed: nothing is kept. A session started with no app (`sessions.ensure`, the
  engine's read session for `windows`) stays until it is idle.
- A call that comes in just as the session ends gets "ended" at once: `_ask` looks at the record while it waits (and once it is gone, gives an answer already on its way 2 s).
- The engine's **read sessions** (`read-...`, [sessions-api.md](sessions-api.md#reads-and-the-tree)) are sessions like
  these, idle after 30 minutes; `session list` shows them and `session detach` ends them.

The record `%LOCALAPPDATA%\uiagent\sessions\<name>.json` stays with the reason, so the next command and `session list`
can say it, until the name is used again or detached. Detaching never closes the app. A session stuck in a call (an app
whose accessibility tree does not answer) is ended by force after 10 seconds; `sessions.kill` (the API's
`POST /api/sessions/<name>/kill`) ends it at once and keeps the record with `ended: "killed"`.

## Who may call

Only this user on this PC. The session listens on a named pipe (`_Listener`) whose access list has one entry, the
user's SID, and that refuses network clients. The pipe's name is random and is in the record; a command also checks that
the pipe belongs to the recorded process. Messages are JSON, never pickles.

## Limits

- An app that replaces its process (Eclipse switching workspace) ends the session: attach again.
- A call waits as long as the tool does. Stopping the command does not stop the call in the session.
- A call on an app that blocks its accessibility tree waits up to UI Automation's transaction timeout (10 s) per request
  ([limitations.md](limitations.md#a-hung-app)); one that hangs anyway is ended by `session detach`.

## Tests

`tests/unit/test_command_call.py`: the commands against a session in the test process with a fake `Session`, over the
real pipe; its last test starts a real process. `tests/integration/test_call.py` (`UIAGENT_BACKGROUND=1`,
`UIAGENT_EXE=<path>` for the exe): the WinForms demo app, then Notepad++ and Eclipse at once in two sessions, all on
the hidden desktop.
