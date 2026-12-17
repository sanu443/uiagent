# 06: A step that can't match or had no effect doesn't cost 10 s or say ok

**What to build:** The user's draft "Create hello.txt" (its step list is in `tests/fixtures/` after this ticket) passes as written.

Shared decisions: [speed addendum](../speed.md), decision 6 and "What was measured".

**Blocked by:** None (can start immediately). Ticket 07 owns `Runner`'s reads and `scope.py`'s reading: change them here only where wildcards need it.

**Status:** ready-for-agent

- [ ] `window "*new* - Notepad++*"` matches as decision 6 says, the same through `select`, `Index` and `scope.window_step`. `window "*new 1 - Notepad++"` doesn't match the saved tab
- [ ] `[label="File name:"]` matches the label "File name", and the other way round, for `=`
- [ ] `type` on a top-level window goes to the control that has the keyboard focus inside it (the window's thread, no focus change). If there is none, the step fails and says to name the control
- [ ] `set_value` on a file dialog's file name is the name the dialog uses. If the value can't be made to hold, the step fails. Check also an existing name, a full path, and Open dialogs
- [ ] A step whose target wasn't found names the nearest controls of that role (at most 3) in its error, so that the agent repairs the selector
- [ ] Saving a Script refuses a name with `*` outside a window step when it can only be meant as a wildcard, or warns: choose what can't break a published Script, and say which here
- [ ] Unit tests that fail first, and the draft run on Notepad++ on a hidden desktop with its own settings folder and a temporary Documents folder
- [ ] Documentation updated: selector tables (README, manual, MCP instructions, Studio's prompt), limitations
