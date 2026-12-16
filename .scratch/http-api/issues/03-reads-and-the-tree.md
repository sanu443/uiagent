# 03: Reads and the tree through sessions, with UIA's own timeouts

**What to build:** Routes for windows, snapshot, find, describe, menu and the tree (one read, and a watch as a long operation), served by the warm session processes of ticket 02, never by a new process per read; UIA's connection and transaction timeouts set so a hung provider can't hang a reader.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** 01, 02

**Status:** ready-for-agent

- [ ] The session process (ticket 02) gains the read operations it lacks, `tree` above all (no MCP tool returns the tree JSON today); routes for `windows`, `snapshot`, `find`, `describe`, `menu`, `tree` answer through a session; JSON equal to the matching command's `--json` (unit test on the fake UIA)
- [ ] A read without a session names the app; the engine opens (or reuses) a session for it on the right desktop and keeps it warm. No process is started per read: a unit test counts process starts across repeated reads
- [ ] `IUIAutomation2` `ConnectionTimeout` / `TransactionTimeout` set where the UIA client is created (`uiagent/_uia.py`), values documented and overridable; measured on a deliberately unresponsive app (the demo app blocked in a handler) that a read fails with a documented error in bounded time instead of hanging. If Windows ignores them for a case, say which, and the session kill (ticket 02) stays the fallback
- [ ] The tree watch is a long operation (contract in `docs/api.md`, ticket 06 defines it if it lands first, else you do): start → id; events resumable by index; cancel; ends when the app ends. One event per change with time and tree
- [ ] Background (hidden desktop) and password masking hold through the routes
- [ ] Documented: `docs/tree.md`, `docs/terminal.md`, `docs/limitations.md` (timeouts), `docs/api.md`, file map, test map, the manual's API section
