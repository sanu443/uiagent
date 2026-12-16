# 07: Exploration and the App Model

**What to build:** Tests that explore an app without an LLM and read the App Model that results.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [ ] With no App Model, starting work gives exit 2 and names both flags; `--no-explore` goes on without a question, and the answer is remembered
- [ ] An Exploration prints its plan first and runs only after the yes
- [ ] A short Survey of Notepad++ ends with an App Model whose summary and pages name a dialog that the witness saw
- [ ] The Survey changed no setting and no open document
- [ ] A running Exploration can be followed and cancelled from another command
- [ ] Export from one data folder and import into a clean one gives the same pages and says what was added
- [ ] Without an LLM provider, the commands that need one say what is missing and exit 1
