# The engine's HTTP API: its contract, and adding a route

Read this before adding or changing a route of the engine (`uiagent/studio/server.py` and the route modules it delegates to), or
before relying on one from outside. Why the API is the public interface: [adr/0005](adr/0005-http-api-is-the-public-interface.md).
Users read [AGENT_MANUAL.md](../AGENT_MANUAL.md) (THE ENGINE, THE CONTRACT, API REFERENCE); this guide is for developers.
**The route list is the manual's API REFERENCE**: every route with its body, answer, questions, events and an example.
Its form and the tests that keep it complete: [manual.md](manual.md#the-api-reference).

## Stability

A documented route, its fields and its questions don't change meaning without a new ADR and a new API version. Adding a route,
a field in a response, an optional field in a request, an event type or a question is allowed and keeps the version. The version
is `VERSION` in `uiagent/studio/api.py`; the engine reports it as `api` in `GET /api/state` and `GET /api/engine`. A client
checks `api` once and ignores fields it doesn't know.

## Finding or starting the engine

- One engine per data folder (`UIAGENT_STUDIO_DIR`, default `%LOCALAPPDATA%\uiagent\studio`). `engine.json` there holds
  `{url, pid, data_dir, started_by, version, desktop}` while it runs; it may be stale, so ask `GET /api/engine` at that `url`.
- None running: `uiagent engine start` (or any command that needs it, or `uiagent studio --auto`) starts one without a window,
  on port 8770 (`UIAGENT_STUDIO_PORT`) or a free port when that is taken, and writes `engine.json`. Code: `engine.running`,
  `engine.ensure`.
- Local only: it binds 127.0.0.1 and nothing else ([commands.md](commands.md#the-engine) has the rest: windows, stopping).

## The checks on every request

Applied in `Handler._route` before dispatch, so every route module inherits them:

- **Host**: the `Host` header must be `127.0.0.1` or `localhost` (any port), else 403 `{"error": "bad host"}` (DNS rebinding).
- **`X-Studio: 1`** on every request that isn't a GET, else 403 `{"error": "missing X-Studio header"}`. A browser can't add it
  cross-site without a CORS preflight, which this server never answers. So a GET must never change anything.

## Errors

Every error body is JSON with at least `error`, a sentence for a person:

| Status | When | Body |
|---|---|---|
| 400 | a request the engine refuses: bad values, a turn already running, a run that could not start (`ValueError`, `PermissionError`, `RuntimeError`, `FileNotFoundError`) | `{"error"}`; a step-list run with invalid Parameter values adds `errors: {name: message}` |
| 403 | the Host or `X-Studio` check | `{"error"}` |
| 404 | unknown route, app, Script, chat, job, provider (any `KeyError`) | `{"error"}` |
| 409 | a **question** (below): nothing was done | `{"error", "asks", "answer_with", <asks>: data, ...}` |
| 504 | a session's tool call did not answer within the request's `timeout` ([sessions-api.md](sessions-api.md#when-a-call-hangs)) | `{"error", "timed_out": true, "session"}` |
| 500 | a bug (the traceback goes to `engine.log`) | `{"error": "Type: message"}` |

## Questions

A 409 means the engine asks something first and did nothing. The body always has:

- `error`: the question in words;
- `asks`: the key naming the question; that key is also in the body with its data (`true` when there is none);
- `answer_with`: the request field that answers it (a body field, or a query parameter for an import); `null` when no field
  does. Send the same request again with that field.

`Handler._json` adds `asks` and `answer_with` to every 409 from the table `QUESTIONS` in `uiagent/studio/api.py`, so a route
builds its body with the key and nothing else. A new question is a row there and here (the test compares the two).

| Key | Asked by | `answer_with` | What it asks, and its data |
|---|---|---|---|
| `danger` | `POST .../scripts/<sid>/run` | `confirm` | steps the App Model marks dangerous; `true` runs them. Data: `[{index, text, why}]` |
| `project_open` | `POST .../scripts/<sid>/run` | `switch` | another or an unknown Project is open: `open`, `restart` or `here`. Data: `{open, target, can_open, warning, unknown?, started?}` |
| `no_playground` | `POST .../scripts/<sid>/run` (Test run), `POST .../jobs/<jid>/start`, `POST /api/sessions/<name>/start` (an app that would start with the user's own settings) | `confirm_real` | there is no playground Project (or no settings of uiagent's own): `true` goes on. Data: `{warning}` |
| `real_project` | `POST .../scripts/<sid>/run` (Test run) | `confirm_real` | a Test run on a real Project: `true` goes on. Data: `{warning}` |
| `already_open` | `POST .../scripts/<sid>/run`, `POST .../script/run`, `POST .../jobs/<jid>/start`, `POST /api/sessions/<name>/attach` and `/start` (`new_instance` inside `args` or at the top level), `POST /api/runs` (with `background`: `use_open` answers too) | `new_instance` | the app is open on the user's desktop. On an engine on the hidden desktop `new_instance: true` starts a second copy there; with `user_desktop: true` in the body (the engine is on the user's desktop too) the field is `use_open` (work in the open copy). Data: `true` |
| `explore_first` | `POST /api/sessions/<name>/start` | `explore` | the app has no App Model and nobody answered "explore this app first?": `false` goes on without, `true` starts nothing (plan an Exploration). Remembered per app, as `POST .../explore-first`. Data: `{app, app_model}` |
| `needs_app` | `POST /api/scripts/import` | `app_path` | no registered app matches the Script: the app's exe, as a query parameter. Data: the manifest's app |
| `needs_project` | `POST /api/scripts/import` | `project_path` | a Project Script with no matching Project: its folder, as a query parameter. Data: the manifest's Project |
| `needs_app_model` | `POST .../scripts/<sid>/runs/<rid>/repair` | none | repair needs the App Model: import or explore it, then ask again. Data: `true` |
| `connected` | `POST /api/providers/copilot/connect` | `again` | Copilot is already connected: `again: true` connects another account or host. Data: the account. The body also has `answer: "--again"`, the command's flag |
| `in_use` | `POST /api/engine/stop`, `POST /api/background/close` | `force` | stop: a Studio window is open, the engine is working, or the user started it: `force: true` stops it anyway. Data: `true`, with the engine info (`windows`, `busy`, `started_by`). Close: an app to close is in use (a running operation on it or with no known app, a running job, a session call on it in flight or given up on by a 504) or does not answer (`backgroundapps.in_use`): `force: true` closes it anyway. Data: `[why]` |

The command line turns every 409 into exit 2 ([commands.md](commands.md)); with `--json` its object has the body's fields
too, while `question` and `answer` there are the command's words and flag.

**"Explore this app first?"** is a standing question with a route of its own:
`GET /api/apps/<id>/explore-first` gives `{app_model, answer}`; it is asked when `app_model` is false and `answer` is null, and
answered with `POST /api/apps/<id>/explore-first {answer: "yes" | "no" | null}` (null forgets the answer). Only a session's
`start` refuses work because of it: 409 `explore_first` until the request says `explore` (true or false) or the app has an
App Model or an answer (http-api ticket 12, `relay.ask_before_start`). The chat and run routes don't: a client reads it
first, as the commands do (`commands/explore.py` `first`, which turns it into exit 2), and the MCP tools refuse on their side
([app-model/explore-first.md](app-model/explore-first.md)); a 409 there would change what the page gets.

## Event streams

- A route that streams answers 200 with `Content-Type: text/event-stream; charset=utf-8`, `Cache-Control: no-store` and
  `Connection: close`; the stream ends when the connection closes (no `Content-Length`).
- Each event is one frame `data: <JSON>` and a blank line; the event's name is its JSON `type` (no `event:` line). A stream of a
  long operation also has `id: <n>` in each frame, the event's number in the operation (from 1). A stream ends with `done`
  (or `exit` for a Python Script or a Script file run; a Script run may add `repair` after its `done`); a stream cut before
  that is an error (`client._events` raises `EngineError`).
- The streams and their types: each streaming route's entry in the manual's API REFERENCE; the runs' in [studio.md](studio.md), the chat
  turn's in [conversations.md](conversations.md), the Script file runs' in `studio/runfiles.py`.
- Writing one: `h._sse_start()`, then `h._sse(obj)` per event (`h._sse(obj, n)` adds the `id:` line); it returns False when
  the reader went away, and the route stops writing.

## Long operations

Work that outlives a request (a step-list Script run, a Python Script run, a Script file run, a chat turn, the tree
watch) is a **long operation**, held by the engine: `uiagent/studio/operations.py` (`Operation`, `Operations`, `start`,
`route`, `stream`, `stream_op`, `after`). Its promise:

- **Started with an id at once.** The route that starts it takes `wait: false` and answers `{id, operation}` (a chat turn:
  `{ok, chat, id}`). Without `wait: false` it answers the operation's event stream, with the id in the header `X-Operation`
  (what the routes did before, so existing callers keep working). Questions and refusals (409, 400) come from that request,
  before anything runs.
- **Events from any point.** `GET /api/operations/<id>/events?after=N` (or the header `Last-Event-ID: N`, which a browser's
  `EventSource` sends when it reconnects): the events after the N-th so far, then live, then the stream closes when it has
  ended. A reader that goes away stops reading; the work goes on.
- **A bounded buffer.** An operation keeps its last `MAX_EVENTS` (10,000) events and at most `MAX_BYTES` (20 MB, as JSON)
  of them; the newest is always kept. Older ones are dropped (`dropped` in its view), their numbers stay. A reader
  whose `after=N` is older than the oldest kept event gets one `gap` event first, `{type: gap, missed, first}` numbered
  as the last dropped event (so a reconnect resumes after it), then the kept events from `first` on
  (`Operation.numbered`). A tree watch's `tree` events are whole trees: a long watch of a big app is what reaches the
  size cap. A chat's `chat/events?after=` reads the same way.
- **A final event and the end are one step.** A turn's `done` and a watch's `done` are added by `Operation.end(..., last=)`
  with the final state, so a reader that gets `done` finds the operation (and the chat's `answering`) ended. A cancel
  hook given after the cancel (`on_cancel`) runs at once.
- **A final state.** `GET /api/operations/<id>`: `state` running, then `done` (it ran to its end; whether the Script passed
  is in `result`), `failed` (it broke off: `result.error`) or `cancelled`; `result` per kind (manual, "Long operations").
- **Never run twice by a re-sent request.** A step-list Script run records `pid` (the app it works on), `key` (app and
  Script) and `request_id` (the caller's own id for the request) on its `Operation`; the view shows `pid` and
  `request_id`. `Handler._run_steps` answers a request whose `request_id` started an operation still kept
  (`Operations.requested`) with that operation and starts nothing, and refuses a run of a Script whose run is `running`
  (`Operations.running_with`: 400 with `operation`). `POST /api/background/close` refuses an app a running operation
  uses (`studio/backgroundapps.py` `in_use`; [background.md](background.md#what-a-run-started)).
- **Cancel** is the only way to stop one: `POST /api/operations/<id>/cancel` -> `{cancelled}` (false when it had ended). It sets
  `Operation.cancelled`, which the work checks between steps, and calls the hooks the work registered (`on_cancel`: kill a
  child process, deny a waiting Approval and stop the CLI conversation).
- **Kept** `KEEP_SECONDS` (30 minutes) after its end, at most `KEEP` (200) ended ones holding at most `KEEP_BYTES`
  (200 MB) of events, the oldest forgotten first; then 404. A Script run's record stays
  on disk (`GET .../scripts/<sid>/runs/<rid>`), a chat turn on its chat (`GET .../chat/events?chat=` rebuilds the last one).

Instances (`kind`): `run` (`Handler._run_steps`, its steps `runs.play`), `python` (`Handler._run_script`), `file` (`studio/runfiles.py`,
`POST /api/runs`), `turn` (`turns.Turn` is an `Operation`; its own routes `chat/events?after=` and `chat/cancel` stay),
`watch` (the tree watch, `studio/treewatch.py`, `POST /api/read/tree/watch`).
**Jobs** (`studio/jobs.py`) predate it and keep their own registry and routes, in the same shape: start is the OK
(`.../jobs/<jid>/start`), state `GET .../jobs/<jid>`, events `.../jobs/<jid>/events?after=N` with `id:` lines, cancel.

**A new long operation**: build an `Operation(kind, title, app_id)`, do the checks that can refuse in the request, then
`operations.start(h.server, op, work, "what")` (a thread inside `engine.working`; what `work(op)` returns is the result, an
exception ends it `failed`) and answer with `Handler._started(op, body)`. `work` emits with `op.emit(ev)`, checks
`op.cancelled` between steps and registers `op.on_cancel(...)` for what can't wait. A child process: `runfiles.relay(op, cmd,
cwd, env)` (lines, `::step` lines, `exit`; cancel kills it and its re-start on the hidden desktop).

## Where a route lives, and adding one

`Handler._api` (`server.py`) is one `if` chain on the path's parts after `/api/`: global routes, then `providers/...`, then
`apps` and `apps/<id>/...`; what matches nothing raises `KeyError` (404). Work on a topic of its own lives in a module with a
`route` function, and `_api` delegates to it with one line:

```python
if p[:1] == ["engine"]:
    return E.route(self, method, p[1:])
```

- **A new route module** (sessions, the tree, runs from a file): write `uiagent/studio/<topic>.py` with
  `route(h, method, rest, q)`, and add one line next to the `engine` one in the global block of `_api`, e.g.
  `if p[:1] == ["sessions"]: return SN.route(self, method, p[1:], q)`. Use a new top-level prefix; `/api/scripts/...` is taken
  (`scripts/import`), and the `apps/<id>/...` block changes most often. Existing examples: `engine.route`,
  `approvals.route`, `jobs.route`, `projectprofile.route`, `operations.route`, `runfiles.route`, `relay.route` (`/api/sessions`: sessions on target apps,
  [sessions-api.md](sessions-api.md)), `reads.route` (`/api/read`: reads and the tree through sessions,
  [sessions-api.md](sessions-api.md#reads-and-the-tree)), `backgroundapps.route` (`/api/background`: the apps uiagent started on
the hidden desktop, [background.md](background.md#what-a-run-started)). `POST /api/report` (a run log's report) is one `if` in
`_api` (`Handler._report`).
- **In the module**: answer with `h._json(obj, status)`, read the body with `h._body()`, stream with `h._sse_start()` /
  `h._sse()`. Raise `KeyError` for your own 404 and `ValueError` / `RuntimeError` for a 400; build a question as
  `h._json({"error": ..., "<key>": data}, 409)` with a key from `QUESTIONS`. Injected fakes and state are attributes of
  `h.server`, read as `getattr(h.server, name, None) or default`.
- **Long work** is a long operation ([above](#long-operations)): `operations.start` runs it inside
  `engine.working(h.server, "what")`, so `engine stop` asks first (`in_use`) and the Studio exe's engine doesn't end under it.
- **Path segments** arrive URL-encoded (`urlparse` doesn't unquote them); a route that takes free text in the path unquotes it.

Adding a route, in the same change: its entry in the manual's API REFERENCE ([manual.md](manual.md#the-api-reference)), a
unit test on the fakes through HTTP (`tests/unit/test_studio.py`: fixtures `dirs`, `server`, `call`; the topic files'
fixtures for the fake app and provider), and its black-box test (`tests/blackbox/test_coverage.py` fails until one calls
it). A new route module also gets a row in `DISPATCH` of `tests/unit/routes.py`, which is how the test reads what the
engine serves; a function there that moved or was renamed fails the test instead of hiding routes.

## What has no route, and why

Every function of the command line has a route, except these, which are not functions of the engine:

| Command | Why no route |
|---|---|
| `mcp` | it is the MCP server over stdio: a client starts it as its own process; sessions are its tools over HTTP |
| `mcp-config` | it prints the config an MCP client reads to start `mcp`; nothing on the engine is asked or changed |
| `studio` | it opens Studio's window (or starts the engine: `engine start`); a running engine is already there |
| `run RECIPE.json` | an old recipe file; the MCP tool `ui_recipe_run` runs one in a session (`POST /api/sessions/NAME/call/ui_recipe_run`) |
| `author` | a client of the chat routes, which are the API |
| `--version` | `GET /api/engine` reports the engine's `version` |

## A client in Python

`uiagent/studio/client.py` `Client` is the client every command uses: route templates with `{}` (`api.get("/api/apps/{}",
app)`), the `X-Studio` header, JSON, files, event streams (`stream`, `follow`); `ApiError(status, data)` for an error answer,
`EngineError` when the engine is unreachable. It may be used as a helper; any HTTP client that follows this contract works.

## Tests

- `tests/unit/test_api_contract.py`: the version in both routes; the question table here equals `api.QUESTIONS`; the
  questions of the engine, Copilot connect and the already-open rule in their shape. The other questions are checked by
  `question()` from that file where their route is tested (`test_studio_runs.py`, `test_studio_repair.py`,
  `test_studio_projects.py`, `test_studio_exchange.py`).
- `tests/unit/test_studio.py` `test_api_guards`: the Host and `X-Studio` checks.
- `tests/unit/test_api_reference.py`: every route the page calls (`routes.page_routes`) and every path word and method the
  engine's dispatch compares with (`routes.served`, the functions of `DISPATCH`) is in the manual's API REFERENCE, and
  every documented route uses only words and methods the dispatch knows. No exceptions: a route the page needs is a
  route an agent may call. `tests/unit/test_manual.py` checks the reference's form.
- `tests/blackbox/test_coverage.py` (group `coverage`): every documented route has a black-box test that calls it.
- `tests/unit/test_studio_operations.py`: long operations through HTTP on the fake app: a run started with `wait: false` and
  read by its id, events from any point (`after`, `Last-Event-ID`), a run that survives its reader, cancel, the list and
  404; Script file runs (`POST /api/runs`: a broken Script fails at its step, `test`'s log and report, cancel kills the
  process, the already-open question); a chat turn as an operation. Jobs' numbered events: `test_studio_jobs.py`.
- `tests/unit/test_run_safety.py`: a second run of a running Script refused, a run request sent again with its
  `request_id` answered by its first run; `POST /api/background/close` refusing an app in use (a running run on it, a
  session call in flight or given up on, an app that does not answer) unless `force`.
