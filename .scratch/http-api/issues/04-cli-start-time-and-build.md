# 04: CLI start time and the build shape

**What to build:** Measure, choose and build the CLI's release shape so a command starts fast; keep the release a frozen build that needs nothing installed.

Shared decisions: [spec](../spec.md).

**Blocked by:** none

**Status:** ready-for-agent

- [ ] Measured on this PC, cold and warm, 10 starts each of `--version` and one engine-backed command: one-file exe (today), `--onedir`, `py -m uiagent` from source. Numbers in `docs/release.md`
- [ ] The choice and its reason recorded (ticket comment + `docs/release.md`); if `--onedir` wins, `build-exe.ps1` builds it for both programs (`uiagent.exe`, `uiagent-studio.exe`), `frozen.py` still finds itself, and `START_TIMEOUT` in `studio/engine.py` is revisited
- [ ] `publish-release.ps1` stages the chosen shape (a onedir build ships as one zip with checksums); `-StageOnly` works; nothing is published
- [ ] `release-tests/run-tests.ps1`, `build-release-tests.ps1` and `tests/blackbox/` (`box.py`'s copy of the exe and its stale-exe check) work with the chosen shape; their unit tests pass
- [ ] Running from source is documented as an alternative for a PC with Python
- [ ] File map, `docs/release.md`, `docs/release-tests.md`, the manual's download section updated
