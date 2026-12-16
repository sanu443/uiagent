# 17: The manual covers every headless function

**What to build:** `AGENT_MANUAL.md` describes every command, option and MCP tool of the exe that ships, and a test keeps it so. The docs route to all the work of this spec by progressive disclosure.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** None (can start immediately). Tickets that add commands later (03, 08, 13, 15, 16) must keep this test passing.

**Status:** ready-for-agent

- [ ] A unit test lists every subcommand and option the CLI parser knows and every tool the MCP server lists, and fails for each one the manual doesn't name, with the missing names; exceptions are few and each has a reason
- [ ] Every command group the manual misses today is documented with its purpose, options, exit codes and an example; each MCP tool with its arguments
- [ ] The manual opens with the application's purpose and the task table (ticket 02); every row leads to a heading that exists
- [ ] The work of tickets 01 and 02 is documented where it belongs (wait states refused on import, `script.opened`, Capability checks with unknown keys, `no-input`), each fact in one place
- [ ] From the repo's root `AGENTS.md`, each behaviour of this spec is reached in at most three reads, by the route root → `uiagent/AGENTS.md` → guide → code; the routing pages only route
