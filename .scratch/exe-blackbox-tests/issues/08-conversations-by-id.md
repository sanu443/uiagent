# 08: Conversations by id

**What to build:** Everything the user does in a chat works with the conversation's id: find it, send a message, wait for the answer, answer an Approval.

Shared decisions: [spec](../spec.md).

**Blocked by:** None (can start immediately). Its black-box tests are written in ticket 09, on the suite of ticket 04

**Status:** ready-for-agent

- [ ] One command lists the conversations of all apps with id, app, title, last change and whether an answer is in progress
- [ ] A message can come from a file or stdin, and quotes, line breaks and Romanian letters arrive unchanged
- [ ] A message can be sent without waiting; another command waits for the answer and prints it, also when it was already finished
- [ ] Stopping the waiting command doesn't stop the answer, and nothing said is lost
- [ ] Approvals are listed, approved and denied by conversation id, from a second command while the turn waits
- [ ] `--json` gives the text, the Script draft, open Approvals and how the turn ended
- [ ] A second message to a conversation that is still answering is refused with a clear error
- [ ] `author` keeps working and shares the code
- [ ] The turns have unit tests on the fake provider; listing, creating, renaming, deleting and the errors without an LLM have CLI tests that ticket 09 moves into the black-box suite
- [ ] The manual shows a whole conversation, command by command
