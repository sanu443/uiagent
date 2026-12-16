# 06: MCP and sessions

**What to build:** Tests that drive apps through the exe's MCP server with a scripted client, and through `call` with sessions. No LLM.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [ ] The tools the server lists are the tools the manual lists, and each is called at least once
- [ ] Over MCP: start Notepad++, read its tree, type, read it back; the witness agrees
- [ ] The same steps work with `call`, with refs kept between commands
- [ ] Two sessions on Notepad++ and Eclipse at the same time don't affect each other
- [ ] An action above the allowed input policy is refused and the app is unchanged
- [ ] A closed app and an unknown session give a clear error and exit 1
- [ ] `mcp-config` writes an entry with which the server starts; `report` describes a failed call
