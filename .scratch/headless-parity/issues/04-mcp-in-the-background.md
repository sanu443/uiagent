# 04: MCP in the background

**What to build:** `uiagent mcp --background` gives an agent the accessibility tools for apps on the hidden desktop, including starting the app there. `mcp-config --background` writes the client entry, and Studio chats can use the same mode.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background)

**Status:** ready-for-agent

- [ ] Claude Code, started with that config, starts Notepad++ in the background, types text and reads it back
- [ ] The MCP handshake and all tools work over stdio on the hidden desktop, from source and from the exe
- [ ] An agent can start a registered app through MCP, with the same already-open rule as ticket 01
- [ ] A Studio chat in background mode reaches the app on the hidden desktop; its safety mode and Approvals still apply
- [ ] The run log and `report` work as before
