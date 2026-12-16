# 11: The API covers the rest, and tests use the CLI only to test the CLI

**What to build:** Routes for what only the CLI can do today, the black-box tests moved off the CLI wherever a route exists, the Witness on the tree-watch route, and a test that keeps it so.

Shared decisions: [spec](../spec.md). Found by the user's question "why do the tests still call the CLI?" (2026-12-16).

**Blocked by:** none (merge `http-api` again after the review fixes land)

**Status:** ready-for-agent

- [ ] Routes for the hidden desktop's apps: list what runs there and close it (today only `uiagent background list / close`), with the same rules (only what uiagent started; `force`), per the contract; any other CLI-only function found on the way (e.g. a log's `report`) gets a route or a written reason why not
- [ ] `test_reading.py` reads through `/api/read/*` (same assertions); `test_exploration.py`, `test_users_app.py`, `test_authoring.py`, `test_operator.py`, `test_scripts.py`, `test_studio.py` use routes for Studio functions and the new background routes for cleanup; `Box.close` cleans up through the API
- [ ] The Witness watches through the tree-watch long operation instead of a `tree --watch` process (its checks in `checks.py` unchanged; must-fail tests still fail)
- [ ] A black-box test fails when a test outside `test_cli.py`, `test_mcp.py` (MCP stdio, `call`/`session`) and `test_suite.py` (`--version`, the stale-exe check) starts the exe, except the Box's one engine bootstrap; exceptions few, each with a reason
- [ ] Suite time before/after recorded in `docs/blackbox-tests.md` ("Times")
- [ ] Docs: manual API reference (new routes, examples), `docs/background.md`, `docs/api.md`, `docs/blackbox-tests.md`, file and test maps; route coverage (`test_api_reference.py`, `test_coverage.py`) stays green
