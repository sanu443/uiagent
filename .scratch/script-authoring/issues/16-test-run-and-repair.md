# 16: Test run and repair

**What to build:** Test run uses the Sandbox (playground Project) when one exists, otherwise warns. A failed run goes into the Script chat automatically; "Repair with agent" on any failed run opens a chat with the failure (or says the App Model is needed). A repaired Script stays draft until a run passes.

**Blocked by:** 05, 08

**Status:** ready-for-agent

- [ ] Failure context (step, expected vs found) appears in the chat
- [ ] Without an App Model, Repair explains why it can't
- [ ] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
