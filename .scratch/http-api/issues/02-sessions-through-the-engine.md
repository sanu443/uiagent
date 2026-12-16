# 02: Sessions and tool calls through the engine

**What to build:** Routes to open, list, call and close sessions on target apps; each session its own process, the engine relays and can kill it.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** done (merged into http-api)

- [x] Routes (in a module of their own, plugged in like `engine.route`): open a session (attach to an app / start a registered app, background or not, input policy), list, call any MCP tool by name with its arguments, close, kill
- [x] A session is the existing session process (`uiagent/sessions.py`); the engine relays over its pipe. The CLI's `call`/`session` keep working, and sessions opened either way are visible to both (or the doc says why not)
- [x] A tool call past its time limit answers with a documented error; the session can then be killed; the engine and another session keep answering (unit test with a fake session that hangs)
- [x] Two sessions on two apps at once don't mix (unit test on fakes; black-box test on the demo app if ticket 05 is merged, else a note for 07)
- [x] The already-open rule and `no-input` policy hold through the routes; questions per the contract
- [x] Documented: `docs/terminal.md` (or a new focused guide linked from `docs/api.md`), file map, test map, and the manual's API section with an example per route

## Comments

**Built** (branch `http-api-02`): `uiagent/studio/relay.py`, plugged in as `/api/sessions` next to `engine`; guide
`docs/sessions-api.md`; tests `tests/unit/test_studio_sessions.py` (19, on the fakes of `test_command_call.py`).

Decisions (no user available):
- **Routes**: `POST /api/sessions/<name>/attach` and `/start` (ui_attach / ui_start; start the process when none runs),
  `POST .../call/<tool>`, `GET /api/sessions[/<name>]`, `DELETE /api/sessions/<name>` (close = `sessions.detach`: polite,
  force after ~13 s), `POST .../kill` (new `sessions.kill`: TerminateProcess now, record kept with `ended: "killed"`).
- **Answers**: `{ok, result}` / `{ok: false, error}` (a failed tool is 200, as in MCP), `ended` when the app closed,
  screenshot as `{image, mime_type}`. 404 for an unknown session or tool.
- **Time limit**: body `timeout` (default 300 s, 0 = none) -> **504** `{error, timed_out, session}`; added to docs/api.md's
  error table. The session stays in the hung call until killed.
- **Caller**: `cwd` (absolute or 400) and `cap` come from the body; the cap is lowered to the engine's own
  `UIAGENT_MAX_POLICY`, so a client can only lower it. `sessions.call/attach` got `caller` and `timeout` parameters.
- **Policy**: `policy` in the open body runs `ui_policy` after the attach; default stays `no-input`.
- **already_open**: 409 in the contract's shape; `new_instance` goes inside `args` (the tool's argument). Explore-first is
  not asked by these routes (ticket 01's decision: the client reads `/api/apps/<id>/explore-first`).
- **For ticket 03**: the session process now dispatches on `op` through `sessions.OPS` (`call` -> `_tool`); a read or
  the tree is a new row plus `sessions.ask(name, op, fields, ...)` (docs/sessions-api.md, "Adding an operation").
- Two sessions at once: unit test on fakes (`test_two_sessions_on_two_apps_keep_their_own_app_and_refs`). Ticket 05 is
  not merged, so **no black-box test on the demo app yet: a note for 07** (open two sessions on two demo-app windows through
  the built engine's API; kill a session mid-call).
