# 10: An LLM plays the user

**What to build:** The three LLM tests: from a wish in plain words to a Script that runs without an LLM, with no person involved.

Shared decisions: [spec](../spec.md).

**Blocked by:** 05 (Script runs, judged by a witness), 08 (Conversations by id)

**Status:** wontfix — replaced by the http-api spec ([../../http-api/spec.md](../../http-api/spec.md), "What happens to the earlier spec")

- [ ] Fixed messages: two conversations used in turn keep their own history, and one of them produces a Notepad++ Script
- [ ] An LLM with only the exe, the manual and a goal holds a conversation by id of at least two messages and publishes a Script, for Notepad++ and for Eclipse
- [ ] It can run only the exe, and it never writes the Script itself; the transcript is checked for both
- [ ] The run log shows that Studio's agent tried steps in the app over MCP before its draft
- [ ] Each published Script then passes twice from a fresh start, with no LLM and another Parameter value, judged by the witness and by files
- [ ] These tests run only when asked for, have two tries and a time limit, and the report says which try passed
- [ ] The user's side and Studio's provider can each be Claude or Copilot; at home both are Claude
- [ ] The transcripts of failed tries are kept
