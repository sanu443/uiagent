# 09: Agent-made Scripts on Notepad++ and Eclipse

**What to build:** Proof on real apps: a Claude chat, driven only by commands, creates, tests and publishes basic Scripts for Notepad++ and Eclipse, all in the background.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 03 (Drive any app from the terminal), 06 (Full Script running from the terminal), 08 ("Explore this app first?")

**Status:** ready-for-agent

- [ ] Notepad++: at least two published Scripts, one typing text in a new tab and one using a dialog such as Find/Replace
- [ ] Eclipse: at least one published Script that makes a small change in a workspace, plus one that only opens and checks something
- [ ] Each Script passes twice from a fresh app start with no LLM, and a separate read-only check confirms the result
- [ ] One Script is broken on purpose, then repaired through the repair flow
- [ ] The focus and cursor checks from ticket 01 hold for the whole session
- [ ] Commands used, timings and problems are in a report in this feature's `runs/` folder; new limits are in the limitations guide
- [ ] Scripts remove the test data they create, or say what they leave; existing user files and tabs are unchanged
