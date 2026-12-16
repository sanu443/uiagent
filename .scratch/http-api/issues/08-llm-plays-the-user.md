# 08: An LLM plays the user through the API

**What to build:** The LLM group (replaces exe-blackbox-tests 10): the user-side LLM gets the manual and a goal and drives the API; start from branch exe-blackbox-tests-10 (5a0fde0).

Shared decisions: [spec](../spec.md).

**Blocked by:** 05, 07

**Status:** ready-for-agent

- [ ] Fixed messages through the API: two conversations used in turn keep their own history, and one produces a Notepad++ Script
- [ ] An LLM with only the build, the manual and a goal holds a conversation by id (at least two messages) through the API and publishes a Script, for Notepad++ and for Eclipse
- [ ] It never writes the Script itself; the transcript is checked
- [ ] The run log shows Studio's agent tried steps in the app over MCP before its draft
- [ ] Each published Script then passes twice from a fresh start with no LLM and another Parameter value, judged by the witness and files
- [ ] Opt-in only, two tries, a time limit, the report says which try passed; failed tries' transcripts kept; real LLM calls counted in the comments
- [ ] Docs: `docs/blackbox-tests.md`, test map
