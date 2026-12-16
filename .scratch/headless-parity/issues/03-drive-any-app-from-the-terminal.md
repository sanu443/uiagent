# 03: Drive any app from the terminal

**What to build:** Attach to an app by window title, process or pid, on either desktop, and then read and act on its accessibility tree with one command per step. The attachment and the `[e12]` refs last between commands.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background), 02 (The engine starts itself, plus the parity test)

**Status:** ready-for-agent

- [ ] Attach, snapshot, click, type, wait and verify work as separate commands on Notepad++ and Eclipse, using refs from an earlier snapshot
- [ ] Every MCP tool can be called from the terminal with the same name, arguments and result, taken from the one tool list
- [ ] Two named sessions on two apps do not disturb each other; a session can be listed and detached
- [ ] A closed app or an expired session gives a clear error and exit code
- [ ] The default input policy stays headless, and `UIAGENT_MAX_POLICY` is respected
