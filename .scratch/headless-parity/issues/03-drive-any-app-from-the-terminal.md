# 03: Drive any app from the terminal

**What to build:** Attach to an app by window title, process or pid, on either desktop, and then read and act on its accessibility tree with one command per step. The attachment and the `[e12]` refs last between commands.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background), 02 (The engine starts itself, plus the parity test)

**Status:** done (2026-12-15)

- [x] Attach, snapshot, click, type, wait and verify work as separate commands on Notepad++ and Eclipse, using refs from an earlier snapshot
- [x] Every MCP tool can be called from the terminal with the same name, arguments and result, taken from the one tool list
- [x] Two named sessions on two apps do not disturb each other; a session can be listed and detached
- [x] A closed app or an expired session gives a clear error and exit code
- [x] The default input policy stays headless, and `UIAGENT_MAX_POLICY` is respected

## Comments

### 2026-12-15, implementation

[docs/terminal.md](../../../docs/terminal.md) explains it; code: `uiagent/sessions.py`, `commands/call.py`, `commands/session.py`.

- **Commands:** `uiagent call <tool> --argument value ... [--args JSON|@FILE|-] [--session NAME] [--background] [--json]`,
  made from `mcp_server.TOOLS`. Tickets that add a tool or argument (04) get the command without touching this code.
  `uiagent session list | detach [NAME]`. `mcp_server.py` is unchanged.
- **Session process:** started by the first `ui_attach` with ticket 04's `background.detach`, on the user's or the hidden
  desktop. It ends when the app closes, after 120 minutes without a command (`--idle`), or when the first attach fails.
- **Who may call:** a named pipe whose only access entry is this user and that refuses network clients.
- **Exit codes:** 0, 1 (also a check that does not hold), 2 (a question).
- **Already open:** `ui_attach --launch` in the background applies ticket 01's rule; the answer is `--new-instance`. If
  `ui_attach` gets an argument `new_instance` (04), the command offers that one and this check accepts it too
  (`sessions._tool`).
- **Fixed on the way:** `RefRegistry` could move a ref to another element that looked like the first one used to
  (Notepad++'s completion list took the text pane's ref after typing). Test in `test_refs_diff.py`.

Checked: `tests/unit/test_command_call.py` (fake `Session` behind the real pipe, one real session process);
`tests/integration/test_call.py` from source and with the built exe: the WinForms demo app, then Notepad++ and Eclipse at
once in two sessions on the hidden desktop, with the foreground window and cursor watched. By hand: idle expiry, screenshot
and the policy cap on a real session; a session hung in a call is ended by `detach` after 10 s; the pipe refuses
`\\localhost` while a standard Python pipe accepts it.

On the user's own desktop only the demo app was driven (once, by hand), so as not to disturb the user.

Not verified: access from another Windows user (the access list was read, no second account was tried); an app running as
administrator.
