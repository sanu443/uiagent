# 02: Sessions and tool calls through the engine

**What to build:** Routes to open, list, call and close sessions on target apps; each session its own process, the engine relays and can kill it.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Routes (in a module of their own, plugged in like `engine.route`): open a session (attach to an app / start a registered app, background or not, input policy), list, call any MCP tool by name with its arguments, close, kill
- [ ] A session is the existing session process (`uiagent/sessions.py`); the engine relays over its pipe. The CLI's `call`/`session` keep working, and sessions opened either way are visible to both (or the doc says why not)
- [ ] A tool call past its time limit answers with a documented error; the session can then be killed; the engine and another session keep answering (unit test with a fake session that hangs)
- [ ] Two sessions on two apps at once don't mix (unit test on fakes; black-box test on the demo app if ticket 05 is merged, else a note for 07)
- [ ] The already-open rule and `no-input` policy hold through the routes; questions per the contract
- [ ] Documented: `docs/terminal.md` (or a new focused guide linked from `docs/api.md`), file map, test map, and the manual's API section with an example per route
