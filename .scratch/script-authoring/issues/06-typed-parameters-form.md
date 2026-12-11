# 06: Typed Parameters and a validated form

**What to build:** Parameters are exactly the values the user named (agent records them). Kinds: text, long text, checkbox, choice, checklist, file/folder path, each tied to its control and screen. Choices offer options measured by Exploration. Form layout decided by the agent. Run disabled until valid.

**Blocked by:** 04

**Status:** ready-for-agent

- [ ] Canned agent turn naming two values → exactly two Parameters with kinds and targets
- [ ] Invalid choice, empty required field or missing path is rejected by the API and blocks Run in the UI
- [ ] A Parameter can be added later through a chat
- [ ] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
