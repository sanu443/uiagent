# 04: Persistent Script chats and agent drafts

**What to build:** "New script" opens a chat; the agent's answer becomes a Script draft (step list, plain-language step text, proposed title). Chats are saved on disk per Script (several per Script) and replace localStorage; reopening one sends the full history to the provider. Tool calls collapsed by default.

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] With a fake provider: New script → canned agent turn → Script draft appears with title
- [ ] Chat survives a Studio restart; the next message sends the earlier turns
- [ ] A Script can hold several chats
- [ ] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
