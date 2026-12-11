# 10: Long chats keep working

**What to build:** when a Script chat nears the model's context, older turns are condensed into a summary saved with the chat; what is sent is summary + recent turns, while the user still sees the full transcript. Large tool outputs are shortened when re-sent.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] With a fake provider and a small limit: the request contains the summary and recent turns, not everything
- [ ] The full transcript is still on disk and shown
