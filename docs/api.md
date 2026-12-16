# The engine's HTTP API: its contract, and adding a route

Read this before adding or changing a route of the engine (`uiagent/studio/server.py` and the route modules it delegates to), or
before relying on one from outside. Why the API is the public interface: [adr/0005](adr/0005-http-api-is-the-public-interface.md).
Users read the API section of [AGENT_MANUAL.md](../AGENT_MANUAL.md); this guide is for developers. The route list is the module
docstring of `uiagent/studio/server.py` (and `engine.py`, `jobs.py` for theirs) until the manual's API reference holds it.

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
| `no_playground` | `POST .../scripts/<sid>/run` (Test run), `POST .../jobs/<jid>/start` | `confirm_real` | there is no playground Project (or no settings of uiagent's own): `true` goes on. Data: `{warning}` |
| `real_project` | `POST .../scripts/<sid>/run` (Test run) | `confirm_real` | a Test run on a real Project: `true` goes on. Data: `{warning}` |
| `already_open` | `POST .../scripts/<sid>/run`, `POST .../script/run`, `POST .../jobs/<jid>/start`, `POST /api/sessions/<name>/attach` and `/start` (there `new_instance` goes inside `args`) | `new_instance` | the app is open on the user's desktop. On an engine on the hidden desktop `new_instance: true` starts a second copy there; with `user_desktop: true` in the body (the engine is on the user's desktop too) the field is `use_open` (work in the open copy). Data: `true` |
| `needs_app` | `POST /api/scripts/import` | `app_path` | no registered app matches the Script: the app's exe, as a query parameter. Data: the manifest's app |
| `needs_project` | `POST /api/scripts/import` | `project_path` | a Project Script with no matching Project: its folder, as a query parameter. Data: the manifest's Project |
| `needs_app_model` | `POST .../scripts/<sid>/runs/<rid>/repair` | none | repair needs the App Model: import or explore it, then ask again. Data: `true` |
| `connected` | `POST /api/providers/copilot/connect` | `again` | Copilot is already connected: `again: true` connects another account or host. Data: the account. The body also has `answer: "--again"`, the command's flag |
| `in_use` | `POST /api/engine/stop` | `force` | a Studio window is open, the engine is working, or the user started it: `force: true` stops it anyway. Data: `true`, with the engine info (`windows`, `busy`, `started_by`) |

The command line turns every 409 into exit 2 ([commands.md](commands.md)); with `--json` its object has the body's fields
too, while `question` and `answer` there are the command's words and flag.

**"Explore this app first?" is not a 409.** It is a standing question with a route of its own:
`GET /api/apps/<id>/explore-first` gives `{app_model, answer}`; it is asked when `app_model` is false and `answer` is null, and
answered with `POST /api/apps/<id>/explore-first {answer: "yes" | "no" | null}` (null forgets the answer). No route refuses
work because of it: a client that starts work on an app (a chat, a run) reads it first, as the commands do
(`commands/explore.py` `first`, which turns it into exit 2), and the MCP tools refuse on their side
([app-model/explore-first.md](app-model/explore-first.md)). Decision of http-api ticket 01: turning it into a 409 on the
chat and run routes would change what the page gets; that waits for a ticket that changes the page with it.

## Event streams

- A route that streams answers 200 with `Content-Type: text/event-stream; charset=utf-8`, `Cache-Control: no-store` and
  `Connection: close`; the stream ends when the connection closes (no `Content-Length`).
- Each event is one frame `data: <JSON>` and a blank line. There is no `event:`, `id:` or `retry:` line: the event's name is
  its JSON `type`. A stream ends with `done` (or `exit` for a Python Script run); only a failed Test run sends one more
  event after `done`, `repair {chat}`. A stream cut before `done` is an error (`client._events` raises `EngineError`).
- The streams and their types: the route list in `server.py`'s docstring; the runs' in [studio.md](studio.md), the chat
  turn's in [conversations.md](conversations.md).
- **Picking one up again** is by the thing's id, not by an event id: `GET /api/apps/<id>/chat/events?chat=<cid>` replays the
  chat's turn from its start (the one running, else the last, from disk after a restart); `GET .../jobs/<jid>/events`
  replays a job's events so far, then follows it. A Script run's stream can't be picked up; its record is
  `GET .../scripts/<sid>/runs/<rid>`.
- Writing one: `h._sse_start()`, then `h._sse(obj)` per event; it returns False when the reader went away, and the route
  stops writing (work held by the engine, like a chat turn, goes on).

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
  `approvals.route`, `jobs.route`, `projectprofile.route`, `relay.route` (`/api/sessions`: sessions on target apps,
  [sessions-api.md](sessions-api.md)).
- **In the module**: answer with `h._json(obj, status)`, read the body with `h._body()`, stream with `h._sse_start()` /
  `h._sse()`. Raise `KeyError` for your own 404 and `ValueError` / `RuntimeError` for a 400; build a question as
  `h._json({"error": ..., "<key>": data}, 409)` with a key from `QUESTIONS`. Injected fakes and state are attributes of
  `h.server`, read as `getattr(h.server, name, None) or default`.
- **Long work** goes inside `engine.working(h.server, "what")`, so `engine stop` asks first (`in_use`) and the Studio exe's
  engine doesn't end under it.
- **Path segments** arrive URL-encoded (`urlparse` doesn't unquote them); a route that takes free text in the path unquotes it.

Adding a route, in the same change: a line in the route list (server.py's docstring, or the module's), the user's
description in the API section of AGENT_MANUAL.md, a unit test on the fakes through HTTP (`tests/unit/test_studio.py`:
fixtures `dirs`, `server`, `call`; the topic files' fixtures for the fake app and provider), and its black-box test.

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
