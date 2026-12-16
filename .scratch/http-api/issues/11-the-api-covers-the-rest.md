# 11: The API covers the rest, and tests use the CLI only to test the CLI

**What to build:** Routes for what only the CLI can do today, the black-box tests moved off the CLI wherever a route exists, the Witness on the tree-watch route, and a test that keeps it so.

Shared decisions: [spec](../spec.md). Found by the user's question "why do the tests still call the CLI?" (2026-12-16).

**Blocked by:** none (merge `http-api` again after the review fixes land)

**Status:** done (merged into http-api)

- [x] Routes for the hidden desktop's apps: list what runs there and close it (today only `uiagent background list / close`), with the same rules (only what uiagent started; `force`), per the contract; any other CLI-only function found on the way (e.g. a log's `report`) gets a route or a written reason why not
- [x] `test_reading.py` reads through `/api/read/*` (same assertions); `test_exploration.py`, `test_users_app.py`, `test_authoring.py`, `test_operator.py`, `test_scripts.py`, `test_studio.py` use routes for Studio functions and the new background routes for cleanup; `Box.close` cleans up through the API
- [x] The Witness watches through the tree-watch long operation instead of a `tree --watch` process (its checks in `checks.py` unchanged; must-fail tests still fail)
- [x] A black-box test fails when a test outside `test_cli.py`, `test_mcp.py` (MCP stdio, `call`/`session`) and `test_suite.py` (`--version`, the stale-exe check) starts the exe, except the Box's one engine bootstrap; exceptions few, each with a reason
- [x] Suite time before/after recorded in `docs/blackbox-tests.md` ("Times")
- [x] Docs: manual API reference (new routes, examples), `docs/background.md`, `docs/api.md`, `docs/blackbox-tests.md`, file and test maps; route coverage (`test_api_reference.py`, `test_coverage.py`) stays green

## Comments

**Built (branch `http-api-11`, 2026-12-16).**
- Routes: `GET /api/background` and `POST /api/background/close {pids?, force?, timeout?}` (`uiagent/studio/backgroundapps.py`,
  logic in `background.py`: `not_started`, `close_from_anywhere`); a pid uiagent did not start is a 404 and nothing closes;
  an app still asking is in `open` of a 200 (the command's exit 2 has no HTTP twin: decided, it is data, not an error). An
  engine on the user's desktop closes through `background close --json` started on the hidden one (window messages don't
  cross desktops). `POST /api/report {log, goal?, commit?}` -> `{log, report, self_check}` (`Handler._report`).
- No route, with the reason in docs/api.md "What has no route": `mcp`, `mcp-config`, `studio`, `run RECIPE`, `author`,
  `--version`.
- Black box: every group drives the API; the Witness is the tree watch read live on a thread (`Api.events`); `Box.launch`
  is a session's `ui_attach launch new_instance`; `Box.close` uses `/api/background`, `/api/sessions`, `engine/stop` (by
  commands only for a Box whose engine never ran). The CLI-specific checks moved to `test_cli.py` (the reading commands'
  exit 1/2, "explore first?" as exit 2, the Author client without a provider, `engine start` finding the running engine).
- The rule: `box.cli_starts_problem` applied by the `box` fixture; `CLI_GROUPS` = cli, mcp, suite; bootstraps
  `engine start --background --json` and `engine start --json` (an engine on the user's desktop, users_app step 1);
  `CLI_EXCEPTIONS` empty. Must-fail: `test_suite.py::test_a_test_that_starts_the_exe_for_a_command_fails`.
- Bugs found on the way: (1) a file run's child was refused (`WinError 5`) when the engine opened a session at the same
  moment: `detach` reset the job's breakaway permission under `outside()`; fixed, `detach` now counts as an `outside()`
  helper (unit test in test_background.py). (2) `ui_start` without an explore answer starts the app (only the commands
  ask first): my first version of the exploration test did that with the registered Notepad++ (no profile), which started
  with the user's own settings on the hidden desktop and rewrote the user's `config.xml` on closing (session.xml content
  unchanged). The test now answers `explore: true`, which starts nothing.
- users_app now ignores a Notepad++ of another black-box run (command line under another `uiagent-bb` run folder): two
  agents' suites at once saw each other's stand-in.
- Times: docs/blackbox-tests.md "Ticket 11": 19.1 min (67 tests) before, 17.5 min (110 tests) after, all passed, no LLM.
