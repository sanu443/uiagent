# 10: Exe-only acceptance test

**What to build:** A new agent gets only `uiagent.exe` and `AGENT_MANUAL.md` in an empty folder and completes the whole flow, showing that the exe and the manual are enough.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 09 (Agent-made Scripts on Notepad++ and Eclipse)

**Status:** done

- [x] The exe runs with no Python, repo or workspace folder reachable, and with a fresh Studio data folder
- [x] The agent registers an app, attaches, reads the tree, chats, creates, tests, publishes and runs a Script, and uses the MCP server, for both Notepad++ and Eclipse
- [x] The agent never reads the source; each place it got stuck is fixed in the manual or the exe, and the test is repeated with another new agent until one finishes unaided
- [x] The manual lists every command with its options, exit codes and an example, and a test fails if a command is missing from it
- [x] Without Claude or Copilot CLI, everything except the LLM features works, and those say what is missing
- [x] The full unit suite passes and the acceptance prompt is kept in the prompts docs for later releases
- [x] Publishing the GitHub release is left to the user's OK

## Comments

- Built: the COMMAND REFERENCE in AGENT_MANUAL.md with `tests/unit/test_manual.py`, `acceptance-test.ps1` + `docs/prompts/acceptance-test.md`,
  `script repair --provider` (default: the provider of the Script's last chat). Run report: [runs/10](../runs/10-exe-only-acceptance.md).
- Rounds 2 and 3 passed, on builds a857ac9 and 2a26454. Round 4, on the last build f05d885, was cut off by the Claude usage limit after
  Notepad++: the Eclipse half has not been done by an agent on that build, only by commands without an LLM. Run it once more before a release.
- Round 3 found that Scripts ignored unknown check keys (a false check passed). Fixed; Scripts made earlier should be rerun.
- "Without the CLIs": the LLM features' messages were checked on build 0ea8b63, the rest on 6e06fe0 and f05d885.
- Nothing was published.
- Round 5 (build 84176fd) and round 6 (build 2c9f681, the manual rewritten so that it needs nothing else, with a Script written by hand as
  an extra task) passed on both apps. What they got stuck on is fixed, among it: a `value` check judged differently by `ui_verify` and a
  Script run, an `expect` batch step without `checks` that crashed, a window pattern that wasn't escaped. The fixes after round 6 were
  checked with commands on the exe, not with another agent. The user then asked for the release.
