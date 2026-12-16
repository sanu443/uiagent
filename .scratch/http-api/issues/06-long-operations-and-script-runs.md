# 06: Long operations, and Script runs from a file

**What to build:** One shape for every long operation (Script runs, Python runs, test runs, jobs, chat turns, the tree watch): started with an id that returns at once, events read from any point and again after a disconnect, cancel, a final state. Convert the existing run routes to it and add routes for running a Script file.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Contract in `docs/api.md` and the manual's API section: start → `{id}` at once; `GET …/<id>` the state (running, done, failed, cancelled, and the result); `GET …/<id>/events?after=N` a `text/event-stream` with an `id:` per event (also `Last-Event-ID`), from any point; `POST …/<id>/cancel`. Events kept in the engine for a documented time after the end
- [ ] One implementation in its own module (chat turns in `studio/turns.py` already hold most of it: generalise, don't duplicate); jobs and turns use it, or their existing routes are documented as instances of it
- [ ] Step-list Script runs (`POST /api/apps/<id>/scripts/<sid>/run`) and Python runs no longer stop when the reader goes away (today they stop/kill the process: `server.py` run loops); they stop only by cancel. Studio's page and the CLI (`operator run`, `script test-run`, `python run`) move to the new shape and keep their visible behaviour; unit tests prove a run survives a dropped reader and is picked up by id
- [ ] New routes run a Script file: an exported zip (`run-script`), a Python file (`run-py`), `test` (sanitized log + failure report); background runs and the already-open rule hold; questions per the contract
- [ ] A must-fail case: a broken Script fails at the broken step
- [ ] Documented: `docs/api.md`, `docs/run-log.md`, `docs/background.md`, `docs/conversations.md` (turns as an instance), file map, test map, manual
- [ ] Coordinate with ticket 05 (black-box suite): its Script-run calls are behind one helper; update that helper if 05 is merged first
