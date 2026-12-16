# 06: Long operations, and Script runs from a file

**What to build:** One shape for every long operation (Script runs, Python runs, test runs, jobs, chat turns, the tree watch): started with an id that returns at once, events read from any point and again after a disconnect, cancel, a final state. Convert the existing run routes to it and add routes for running a Script file.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** 01

**Status:** done (merged into http-api; black-box coverage of POST /api/runs left to 05/07)

- [x] Contract in `docs/api.md` and the manual's API section: start → `{id}` at once; `GET …/<id>` the state (running, done, failed, cancelled, and the result); `GET …/<id>/events?after=N` a `text/event-stream` with an `id:` per event (also `Last-Event-ID`), from any point; `POST …/<id>/cancel`. Events kept in the engine for a documented time after the end
- [x] One implementation in its own module (chat turns in `studio/turns.py` already hold most of it: generalise, don't duplicate); jobs and turns use it, or their existing routes are documented as instances of it
- [x] Step-list Script runs (`POST /api/apps/<id>/scripts/<sid>/run`) and Python runs no longer stop when the reader goes away (today they stop/kill the process: `server.py` run loops); they stop only by cancel. Studio's page and the CLI (`operator run`, `script test-run`, `python run`) move to the new shape and keep their visible behaviour; unit tests prove a run survives a dropped reader and is picked up by id
- [x] New routes run a Script file: an exported zip (`run-script`), a Python file (`run-py`), `test` (sanitized log + failure report); background runs and the already-open rule hold; questions per the contract
- [x] A must-fail case: a broken Script fails at the broken step
- [x] Documented: `docs/api.md`, `docs/run-log.md`, `docs/background.md`, `docs/conversations.md` (turns as an instance), file map, test map, manual
- [x] Coordinate with ticket 05 (black-box suite): its Script-run calls are behind one helper; update that helper if 05 is merged first

## Comments

Built on branch `http-api-06` (decisions taken without the user, as RULES.md asks):

- **One module**: `uiagent/studio/operations.py` (`Operation`, `Operations`, `start`, `route`, `stream`, `after`), generalised
  from `turns.Turn`, which is now an `Operation` subclass (kind `turn`). Generic routes `GET /api/operations[/<id>]`,
  `.../<id>/events?after=N` (or `Last-Event-ID`; `id:` per frame), `POST .../<id>/cancel`. States running → done | failed |
  cancelled; `done` = ran to its end (a Script's pass/fail is `result.ok`). Kept 30 min after the end, at most 200.
- **Compatible start routes**: `POST .../scripts/<sid>/run`, `.../script/run` and `.../chat` take `wait: false` → `{id, ...}` at
  once; without it they still answer the stream (now a reader of the operation, header `X-Operation`). So the API version
  stays 1 and ticket 05's helper keeps working unchanged; the page and the CLI (`operator run`, `script test-run`,
  `author test-run`, `python run`) moved to `wait: false` + `GET /api/operations/<id>/events`. Ctrl+C in those commands
  cancels the run (what it did before, by closing the stream). Closing the page no longer stops a run (the ticket's point).
- **Jobs** keep their registry and routes (documented as an instance); their events stream got `after` / `Last-Event-ID` and
  `id:` lines through the shared writer.
- **Script file runs**: one route `POST /api/runs {command: test|run-script|run-py, target, cwd?, params, set?, background?,
  new_instance?, use_open?, start?, goal?, strict?, names_only?, log?, wait?}` (`studio/runfiles.py`). The engine runs the
  command as a child (frozen.self_command, the warm-session rule doesn't apply: a run is long), relays `line`/`step`/`exit`;
  result `{code, ok, seconds, log?, report?, question?}`. Already-open rule checked before start for `test`/`run-script`
  (409 `already_open`); `run-py` names no app, its child asks (exit 2, `result.question`). `run-py --background` added to
  the CLI so all three take it. Cancel kills the child and its own re-start on the hidden desktop (same image name, by pid);
  apps a Script started stay.
- Unit tests: `tests/unit/test_studio_operations.py` (14), `test_studio_jobs.py` (+1), `test_background.py` (+1). Black-box
  coverage of `/api/runs` on the build is for ticket 05/07.
- Known flaky on the base too (not this ticket): `test_studio_author.py::test_an_approval_round_trip` fails about 1 in 6.
- Code review (2026-12-16): "Coordinate with ticket 05" ticked. Overtaken: ticket 05 merged with its Script-run calls
  behind one helper, `tests/blackbox/api.py` (`run_script` / `run_python` / `run_file`), which already goes through the
  long-operation routes of this ticket; nothing left to update.
- Code review fixes: the flaky `test_an_approval_round_trip` was a race (a turn emitted `done` before it ended, so a
  reader could still see it `running`): `Turn.finish` ends it and adds `done` in one step (`Operation.end(..., last=)`);
  the test file passed 20 runs of 20. Also: `on_cancel` after a cancel runs at once; buffers bounded (`MAX_EVENTS`,
  `MAX_BYTES`, a `gap` event for a reader from before them; `KEEP_BYTES` for ended ones); docs/api.md "Long operations".
