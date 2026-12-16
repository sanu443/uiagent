# 02: The engine starts itself, plus the parity test

**What to build:** A command that needs Studio's engine starts it without a window, or uses the running one. Apps (list, find program, add, change, forget, load sample), settings, provider sign-in state, login, token, logout and models all have commands.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] With no Studio running, one command registers Notepad++ and a second lists it
- [ ] The engine can be shown, started and stopped by command; stopping never ends an engine the user's Studio window is using without asking
- [ ] Every command offers JSON output and the same exit codes: 0 done, 1 failed, 2 a question to answer
- [ ] Provider login opens its console on the user's desktop, even if the engine is in the background
- [ ] Tokens are read from stdin or the environment, never echoed or logged
- [ ] The parity test finds every route the page calls and fails on one with neither a command nor an entry in the list of missing commands
- [ ] Existing `author` commands keep working and no longer need Studio started by hand
