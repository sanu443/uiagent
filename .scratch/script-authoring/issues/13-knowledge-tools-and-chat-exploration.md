# 13: Agent explores by itself during a chat

**What to build:** new uiagent MCP tools that let the agent write Screen cards, Capabilities, online doc pages and Project profile entries as structured entries (App Model regenerates its tree). In Script chats the agent explores by itself with act tools on by default; on a real Project it asks before any state-changing action; in a Sandbox (playground Project) it acts freely.

**Blocked by:** 04, 11

**Status:** ready-for-agent

- [ ] Tested at the explore() seam: entries written through the tools appear in the Markdown tree with correct Knowledge status
- [ ] A state-changing action outside a Sandbox is refused until approved
- [ ] The agent still has no general file write access
