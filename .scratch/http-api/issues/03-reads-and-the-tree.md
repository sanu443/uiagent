# 03: Reads and the tree through the engine

**What to build:** Routes for windows, snapshot, find, describe, menu and the tree (one read and a watch stream), run outside the engine's process.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Routes for `windows`, `snapshot`, `find`, `describe`, `menu`, `tree`; JSON equal to the matching command's `--json` (unit test compares both on the fake UIA)
- [ ] `tree` watch as an event stream: one event per change with time and tree; ends when the client goes away or the app ends, documented
- [ ] Reads run in a child process or a session, never in the engine's process; a hung read times out with a documented error and the engine keeps answering
- [ ] `--background` equivalent (hidden desktop) and password masking hold through the routes
- [ ] Documented: `docs/tree.md`, `docs/api.md` pointer, file map, test map, manual API section
