# 05: The black-box suite drives the API

**What to build:** The Box starts the build's engine once and tests Studio's functions through routes; port exe-blackbox-tests 09's groups (branch exe-blackbox-tests-09) to routes.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] `tests/blackbox/` gets a stdlib HTTP client (never imports uiagent; the existing test enforcing that stays green); the Box starts `studio --auto` from its copy of the build with its own data folder, port and hidden desktop, once, and ends it at `close`
- [ ] Ported from bb-09 to routes: apps/projects/settings; Scripts (save, compare, roll back, test-run, publish; an unproven repair can't be published); Parameters (types, validation, files of both scopes); Operator (published revision not newer draft, history, export/import into a clean data folder); Python Scripts (save, run, failing one); engine (starts, reused, stop asks while busy); provider state read without sign-in; conversations without an LLM (list, create, rename, delete, errors)
- [ ] Existing groups (reading, scripts, mcp, exploration, users_app) keep passing; where they used a CLI command only to reach Studio, they use the route
- [ ] A small `cli` group checks the CLI's contract on a few commands (`--json`, exit 0/1/2, a question naming its flag)
- [ ] Each group keeps a test that must fail
- [ ] The whole suite runs on an exe built from this branch; times before/after in `docs/blackbox-tests.md`
- [ ] `docs/blackbox-tests.md`, test map updated
