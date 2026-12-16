# 01: The contract, and ADR 0005

**What to build:** Write down the HTTP API's contract and make it the public interface in the docs; normalise the few places where routes disagree with it.

Shared decisions: [spec](../spec.md).

**Blocked by:** none

**Status:** ready-for-agent

- [ ] `docs/adr/0005-…` (the engine's HTTP API is the public interface; local only; CLI a convenience; MCP unchanged) supersedes 0004, whose status line says so
- [ ] GLOSSARY: API, engine, headless (through the API, the CLI or MCP, not by clicking Studio)
- [ ] `docs/api.md` (developer guide): stability rule, the error shape, questions (every 409 key, what it asks, the field that answers it), `X-Studio` and Host checks, event streams (framing, names, resuming by id), finding/starting the engine, where new route modules plug in, adding a route
- [ ] `GET /api/state` and `GET /api/engine` report an `api` version; a unit test holds it
- [ ] Every existing 409 carries the documented shape (a unit test lists the questions and checks each route's answer on the fakes); differences found are normalised without breaking the page or the CLI
- [ ] `docs/headless.md`, `docs/commands.md`, `uiagent/AGENTS.md` (task table + ADR row) and root routing point to the API first; `test_docs.py` passes
- [ ] `AGENT_MANUAL.md` gets a short "The API" section stub (engine, contract) that ticket 07 completes; don't restructure the rest
