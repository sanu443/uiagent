# Sessions through the engine: `/api/sessions`

Read this before changing the session routes, or before adding an operation that runs in a session's process (ticket 03
of http-api routes the reads and the tree through here). The routes are `uiagent/studio/relay.py` (the users' route list is the manual's API REFERENCE,
"Sessions"); the session process is `uiagent/sessions.py` ([terminal.md](terminal.md) describes it, its pipe and how it
ends). The contract every route follows is [api.md](api.md); users read AGENT_MANUAL.md, API REFERENCE, "Sessions".

## How a call travels

```
client --HTTP--> engine (relay.route, one thread per request) --named pipe--> session process (sessions.serve)
                                                                              one MCP Server, one call at a time
```

- **One process per session, none per call.** The engine starts the process with the first `attach` / `start`
  (`sessions.attach` → `_start` → `background.detach`, on the user's desktop or, with `background: true`, the hidden one)
  and then opens one pipe connection per call. Pipes don't belong to a desktop, so an engine on either desktop reaches
  sessions on both.
- **The same sessions as `uiagent call`.** The routes use `sessions.attach / call / detach / kill / record / sessions`,
  so the records in `%LOCALAPPDATA%\uiagent\sessions\` are shared: a session opened by a command is listed and called by
  the API, and the other way round (an engine with another `LOCALAPPDATA` sees other sessions).
- **The caller is the HTTP client, not the engine.** A message carries `cwd` and `cap`; `sessions._caller()` fills them
  from the command that calls, `relay._caller(body)` from the request: `cwd` (absolute, else 400; none: the session's own
  folder) and `cap`, lowered to the engine's own `UIAGENT_MAX_POLICY` (`actions.lower_cap`). The session applies the
  lower of that and its own cap, so a client can only lower it.
- **Policy.** A session starts with `no-input`; `policy` in the open body runs `ui_policy` right after the attach.

## When a call hangs

A UIA call that never returns holds its session's process only (one loop thread), never the engine: each request has its
own thread, and `sessions._ask` gives up after the body's `timeout` (default `relay.TIMEOUT`, 300 s; `0` or null waits for
ever). The route then answers 504 `{error, timed_out: true, session}`. The session is still in the call; later calls
queue behind it. `POST .../kill` ends the process at once (`sessions.kill` → `background.kill`, TerminateProcess) and
keeps the record with `ended: "killed"`; the app stays open. `DELETE` (close) asks the session to end first and kills
it after about 13 s when it doesn't answer (`sessions.detach`). While a call runs it counts as the engine's work
(`engine.working`), so `engine stop` asks first. `relay.busy()` lists the sessions with a call in flight, and those
whose last call got a 504 until a later call answers (the app may still be doing it, such as a click that started a
flash): `POST /api/background/close` refuses their apps (`in_use`, [background.md](background.md#what-a-run-started)).

## Answers

- A tool's MCP result becomes `{ok: true, result}` or `{ok: false, error}` (`relay._reply`): `result` is the parsed JSON
  of the tool's text, else the text; an image is `{image: base64, mime_type}`. A failed tool is 200 with `ok: false`, as in
  MCP: the call was relayed. A check that does not hold is `ok: true` with `result.ok: false`.
- `ended` (why) when the app closed with this call or before it; also for a session whose record says it ended.
- The already-open rule (a `launch` or `ui_start` in the background while the program is open on the user's desktop) is the
  409 question `already_open`; it is answered by `new_instance: true` inside `args` (the tool's own argument) or at the top
  of the body (`relay.ANSWERS`: `new_instance`, `explore`, `confirm_real` are copied into `args`).
- `start` asks before anything starts (`relay.ask_before_start`, ticket 12): 409 `explore_first` for an app with no App
  Model and no answer, until `explore` is given; then, when the app isn't running on the session's desktop, it starts with
  the profile's own settings (`new_instance` with `${own_settings}`, so `new_instance` is set for it), and an app whose
  profile has none is 409 `no_playground`, answered by `confirm_real: true` (the user's own settings). An app already
  running on that desktop is attached to without asking.
- 404: no such session (never opened, or closed), or no such tool.

## Reads and the tree

`uiagent/studio/reads.py` (API REFERENCE, "Reads and the tree") answers the reading commands over HTTP from the session
processes, never from a process started per read (a process sees only its own desktop's apps, and only a process can be
killed when UI Automation hangs).

- **One answer for both sides.** `uiagent/reads.py` `read(session, what, args)` is what the commands print with `--json`
  and what the session's op `read` returns, so a route's `result` equals the command's JSON.
- **In a named session**: `POST /api/sessions/<name>/read/<what>` (routed by `relay.route` to `reads.in_session`): the
  session's own `Session`, so `find` and `snapshot` give the refs its tool calls take. It queues behind that session's calls.
- **Naming the app**: `POST /api/read/<what>` with `window` / `process` / `pid`: `reads.session_for` reuses a running
  **read session** (name `read-<app>-<user|bg>-<hex>`, prefix `PREFIX`) on the asked desktop whose record matches the app
  (pid, else process and window regex against the recorded title) and whose app still runs (a session notices its app's
  end a moment later), else opens one with `ui_attach` (`READ_IDLE` 30
  minutes; `wait_window` is the attach's wait). `windows` names no app: any read session on that desktop, else one with no
  app (`sessions.ensure`; a session whose first message is a read stays open without an app). A lock keeps two reads from
  opening two sessions for one app. A failed attach is 200 `{ok: false, error}`, and no session stays.
- **The watch** (`POST /api/read/tree/watch`, `studio/treewatch.py`): a long operation (kind `watch`, [api.md](api.md#long-operations))
  whose work asks the read session's op `tree_changed` every `interval`; [tree.md](tree.md) has its events and ends.
- **A hung app**: each read checks that the app's windows answer ([limitations.md](limitations.md#a-hung-app)) and is then
  `{ok: false, error: "... does not answer ..."}`.

## Adding an operation to the session process

A message is `{op, ...fields, cwd, cap}`. `sessions.OPS` maps `op` to a function `(server, msg) -> reply` beside `_tool`
(the one for `call`; `read` and `tree_changed` for the reads, through `_data`, which turns an error into `isError` text and
marks a moment in which the tree can't be read `unreadable`); the loop in `serve` answers an unknown `op` with an error. The client side is `sessions.ask(name,
op, fields, background, caller, timeout)`; `call` is `ask(name, "call", {tool, args}, ...)`. A new op runs in the same
process, in order with the calls, under the caller's folder and cap only if it uses them as `_tool` does.

## Tests

`tests/unit/test_studio_reads.py`: the reads and the watch, with sessions as threads holding a real `Session` over the fake
UI Automation (`fakeuia.py`): each read equals the command's `--json`, one process for many reads of an app, the hidden
desktop, a missing app, a closed app, an app that doesn't answer, the watch's events, ends and cancel.
`tests/unit/test_studio_sessions.py`: the routes on the engine's `Handler` with sessions as threads of the test, each a
fake `Session` behind the real pipe (fixtures `pc` and `FakeSession` of `test_command_call.py`): refs kept between calls,
two sessions on two apps, close and 404s, a closed app, a call that hangs (504, the other session and the engine answer,
kill), the engine's work, the already-open question, desktops, policy and caps, `cwd`, a screenshot, the same sessions
from the command line, `start` of a registered app. Black-box tests on the built exe: with http-api ticket 05/07.
