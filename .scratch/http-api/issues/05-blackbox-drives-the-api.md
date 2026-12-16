# 05: The black-box suite drives the API

**What to build:** The Box starts the build's engine once and tests Studio's functions through routes; port exe-blackbox-tests 09's groups (branch exe-blackbox-tests-09) to routes.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** done (merged into http-api)

- [x] `tests/blackbox/` gets a stdlib HTTP client (never imports uiagent; the existing test enforcing that stays green); the Box starts `studio --auto` from its copy of the build with its own data folder, port and hidden desktop, once, and ends it at `close`
- [x] Ported from bb-09 to routes: apps/projects/settings; Scripts (save, compare, roll back, test-run, publish; an unproven repair can't be published); Parameters (types, validation, files of both scopes); Operator (published revision not newer draft, history, export/import into a clean data folder); Python Scripts (save, run, failing one); engine (starts, reused, stop asks while busy); provider state read without sign-in; conversations without an LLM (list, create, rename, delete, errors)
- [x] Existing groups (reading, scripts, mcp, exploration, users_app) keep passing; where they used a CLI command only to reach Studio, they use the route
- [x] A small `cli` group checks the CLI's contract on a few commands (`--json`, exit 0/1/2, a question naming its flag)
- [x] Each group keeps a test that must fail
- [x] The whole suite runs on an exe built from this branch; times before/after in `docs/blackbox-tests.md`
- [x] `docs/blackbox-tests.md`, test map updated

## Comments

**Built** (2026-12-16, branch `http-api-05`):
- `tests/blackbox/api.py`: a stdlib client (`Api`: get/post/delete/stream, status asserted like `Box.run`'s exit code, every
  request in `commands.log`). Script runs only through `Api.run_script` / `run_python` / `run_file`, which start the run as a
  long operation (`wait: false` -> id) and read `/api/operations/<id>/events` (ticket 06's shape): a change of how runs start
  stays there. `POST /api/runs` is covered by `test_scripts.py` (a zip as `run-script`) and `test_authoring.py` (`run-py`).
- `box.py`: `box.api` (started at first use, once per Box), `engine(env)` for a second data folder, `add_app`,
  `register_notepad_pp`, `fake_claude` (bb-09's `fakes/claude.cs`), `copy_build` + `EXE` (the one place that knows the build's
  shape; ticket 04's `_internal\` copy moved there). `close` stops the engine through the API. `conftest.remove` retries.
- Groups through routes: `studio`, `chats`, `authoring`, `operator` (ported from bb-09), `cli` (new). `exploration`,
  `scripts` (the zip test), `users_app` (its job list) now reach Studio through the API.

Decisions (no user available):
- **The engine is started by `engine start --background --json`**, which is how `studio --auto` gets onto the Box's hidden
  desktop (a `Popen` can't choose a desktop); the test asserts `desktop`, `started_by` and that a command reuses it.
- **Commands stay where the command is the subject**: the reading commands and `test`, MCP and `call`, the Author client,
  "explore this app first?" as exit 2, and `users_app` (an engine a command starts on the user's desktop and its questions).
  The Witness stays `tree --watch` (the spec allows the route; a process of its own keeps watching while the engine works).
- **Not ported from bb-09**: the Author client test, `copilot`, `coverage` and `call`'s every-other-tool test: CLI-only or
  owned by tickets 02/07 (coverage becomes "every documented route has a black-box test").

Found and fixed (unit test first, then the black-box test):
- `POST /api/settings` saved any key and value; only `settings set` checked them. Now `store.check_settings` refuses an unknown
  key, a value outside a setting's choices, a non-number for a number: 400 naming it, nothing saved
  (`test_studio.py::test_a_wrong_setting_is_refused_by_the_route_and_changes_nothing`).
- A checkbox Parameter given `"maybe"` ran as false; only `params` refused it. `script.problems` now refuses a value that is
  neither true nor false, checked as given (`runs.prepare`) (`test_studio_params.py`).
- A failed Test run's stream sends `repair` after `done`: docs/api.md and the manual said a stream ends with `done`
  (reconciled with ticket 06's wording in the merge).

Left for later (ticket 07 or a follow-up): Parameter files (`POST .../sets`) still drop unknown names silently and keep a
checkbox's "maybe" (refused when the file is used); `params create` checks both.

Seen: whole suite on the build of `92f6b2a` (merged with http-api `7a2353a`, folder build): **67 passed in 19.1 min**
(before: 34.7 min for the six existing groups on the one-file exe + 17.0 min for bb-09's four groups; per group in
docs/blackbox-tests.md "Times"). Unit suite after the last merge: 1042 passed (earlier, one test failed once and passed on rerun:
`test_studio_author.py::test_an_approval_round_trip`, timing; not touched here). No LLM call was made.
