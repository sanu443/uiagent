# 06: Script runs from a file through the engine

**What to build:** Routes that run a Script file (step list, exported zip, Python) like run-script/run-py/test, with the event stream of the existing run route, background and the run log.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Routes for: run an exported Script zip (`run-script`), a Python Script file (`run-py`), `test` (one Script with the sanitized log and failure report); same event names as `POST .../scripts/<sid>/run`
- [ ] Background runs (hidden desktop) and the already-open rule hold; questions per the contract
- [ ] The run's process is killable through a route and the engine keeps answering
- [ ] Unit tests on `scriptapp.py` / fake Script app; a must-fail case (a broken Script fails at the broken step)
- [ ] Documented: `docs/run-log.md` / `docs/background.md` as owners, `docs/api.md` pointer, file map, test map, manual API section
