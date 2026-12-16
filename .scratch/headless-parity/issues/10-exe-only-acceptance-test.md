# 10: Exe-only acceptance test

**What to build:** A new agent gets only `uiagent.exe` and `AGENT_MANUAL.md` in an empty folder and completes the whole flow, showing that the exe and the manual are enough.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 09 (Agent-made Scripts on Notepad++ and Eclipse)

**Status:** ready-for-agent

- [ ] The exe runs with no Python, repo or workspace folder reachable, and with a fresh Studio data folder
- [ ] The agent registers an app, attaches, reads the tree, chats, creates, tests, publishes and runs a Script, and uses the MCP server, for both Notepad++ and Eclipse
- [ ] The agent never reads the source; each place it got stuck is fixed in the manual or the exe, and the test is repeated with another new agent until one finishes unaided
- [ ] The manual lists every command with its options, exit codes and an example, and a test fails if a command is missing from it
- [ ] Without Claude or Copilot CLI, everything except the LLM features works, and those say what is missing
- [ ] The full unit suite passes and the acceptance prompt is kept in the prompts docs for later releases
- [ ] Publishing the GitHub release is left to the user's OK
