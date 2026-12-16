# 05: Full Script creation from the terminal

**What to build:** The whole Author flow without the GUI: manage chats, talk to the agent, stop an answer, see drafts, edit and save a Script, set Parameters and Parameter files, compare and roll back Revisions, Test run, repair and Publish.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 02 (The engine starts itself, plus the parity test)

**Status:** ready-for-agent

- [ ] Chats can be listed, read, renamed, changed (provider, model, tools), cancelled, reset and deleted by command
- [ ] A Script can be created or saved from a JSON file without an LLM, then read, shown as Python and deleted
- [ ] Revisions can be listed, shown, compared, rolled back and published
- [ ] Author Parameter files can be listed, created, changed, renamed, made default and deleted
- [ ] A failed Test run can be sent to repair, and the repaired Script still needs a passing run before Publish
- [ ] Tests cover the flow with the fake provider; one real Claude chat is recorded in Comments
- [ ] These routes are gone from the parity test's missing list
