# 01: The contract, and ADR 0005

**What to build:** Write down the HTTP API's contract and make it the public interface in the docs; normalise the few places where routes disagree with it.

Shared decisions: [spec](../spec.md).

**Blocked by:** none

**Status:** done (merged into http-api, aff6464)

- [x] `docs/adr/0005-…` (the engine's HTTP API is the public interface; local only; CLI a convenience; MCP unchanged) supersedes 0004, whose status line says so
- [x] GLOSSARY: API, engine, headless (through the API, the CLI or MCP, not by clicking Studio)
- [x] `docs/api.md` (developer guide): stability rule, the error shape, questions (every 409 key, what it asks, the field that answers it), `X-Studio` and Host checks, event streams (framing, names, resuming by id), finding/starting the engine, where new route modules plug in, adding a route
- [x] `GET /api/state` and `GET /api/engine` report an `api` version; a unit test holds it
- [x] Every existing 409 carries the documented shape (a unit test lists the questions and checks each route's answer on the fakes); differences found are normalised without breaking the page or the CLI
- [x] `docs/headless.md`, `docs/commands.md`, `uiagent/AGENTS.md` (task table + ADR row) and root routing point to the API first; `test_docs.py` passes
- [x] `AGENT_MANUAL.md` gets a short "The API" section stub (engine, contract) that ticket 07 completes; don't restructure the rest

## Comments

Built on `http-api-01` (decisions taken without asking, per the rules):

- **Question shape.** Every 409 keeps its body and gains `asks` (the question key, still present with its data) and
  `answer_with` (the request field that answers it; null for `needs_app_model`). Added centrally: `Handler._json` runs
  `uiagent/studio/api.py` `question()` on every 409, from the table `QUESTIONS`. Names chosen so they don't collide with the
  CLI's `--json` keys `question` (its text) and `answer` (its flag); the CLI output only gains the two fields.
- **Differences normalised:** engine stop had no question key: it now carries `in_use: true` (answer `force`); Copilot
  connect's `answer: "--again"` (a CLI flag in an HTTP body) stays for the CLI, and the HTTP answer is `answer_with: "again"`;
  `already_open` is answered by `new_instance`, or `use_open` when the body has `user_desktop` (one key, the field depends on
  where the engine is). No route body lost a field; the page and the CLI are unchanged.
- **Explore-first** stays a standing question with its own route (`GET/POST /api/apps/<id>/explore-first`), not a 409:
  turning it into a 409 on chat/run routes would change what the page gets. Documented in docs/api.md "Questions" and in the
  manual's THE API section. A later ticket that changes the page may make it a 409.
- **API version** `api: 1` in `GET /api/state` and `GET /api/engine` (`api.VERSION`).
- **Where route modules plug in:** docs/api.md "Where a route lives": one line next to `engine` in `_api`'s global block,
  `route(h, method, rest, q)`, a new top-level prefix (not `/api/scripts/...`).
- Tests: `tests/unit/test_api_contract.py` (version, table in docs/api.md == `api.QUESTIONS` == the spec's list, engine stop,
  Copilot connect, already_open both ways); `question()` is asserted at the existing 409 sites in test_studio_runs, _repair,
  _projects, _exchange. Root routing: the uiagent row of the home repo's root AGENTS.md (outside this repo, edited in place).
- AGENT_MANUAL.md: `## THE API` stub before COMMANDS plus a WHAT TO READ row; ticket 07 completes it (route reference).
