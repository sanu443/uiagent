# 08: Conversations by id

**What to build:** Everything the user does in a chat works with the conversation's id: find it, send a message, wait for the answer, answer an Approval.

Shared decisions: [spec](../spec.md).

**Blocked by:** None (can start immediately). Its black-box tests are written in ticket 09, on the suite of ticket 04

**Status:** ready-for-agent

- [x] One command lists the conversations of all apps with id, app, title, last change and whether an answer is in progress
- [x] A message can come from a file or stdin, and quotes, line breaks and Romanian letters arrive unchanged
- [x] A message can be sent without waiting; another command waits for the answer and prints it, also when it was already finished
- [x] Stopping the waiting command doesn't stop the answer, and nothing said is lost
- [x] Approvals are listed, approved and denied by conversation id, from a second command while the turn waits
- [x] `--json` gives the text, the Script draft, open Approvals and how the turn ended
- [x] A second message to a conversation that is still answering is refused with a clear error
- [x] `author` keeps working and shares the code
- [x] The turns have unit tests on the fake provider; listing, creating, renaming, deleting and the errors without an LLM have CLI tests that ticket 09 moves into the black-box suite
- [x] The manual shows a whole conversation, command by command

## Comments

### 2026-12-16, built on `exe-blackbox-tests-08`

Orchestrator decisions applied (DECISIONS.md, ticket 08)
- A turn belongs to the engine, not to the command that started it: closing `chat say`, `chat wait` or the page doesn't stop it;
  `chat cancel` and the page's Stop do. How a turn ended is stored on disk with the chat. A second message to a busy chat is
  refused in the engine, so the page gets the same refusal. An action that needs an Approval now waits for the answer inside the
  turn, with a time limit after which it counts as denied, and the stored transcript says so.

Decisions (no user available)
- New module `uiagent/studio/turns.py`: `Turn` (event buffer that any number of readers follow from the start), `Busy`, `ending`,
  `replay`. `Conversations.begin` checks and registers a turn in one locked step; `_chat` = `_prepare` (errors before anything is
  saved) + `_turn` in its own thread. Eviction of the four warm CLI processes skips a chat that is answering.
- Busy is HTTP 400 (not 409, which commands read as a question, exit 2): exit 1, "chat X is still answering: wait for it (uiagent
  chat wait APP CHAT) or stop it (uiagent chat cancel APP CHAT)".
- How a turn ended: `ended` on the assistant message, one of `answered`, `approval`, `failed`, `cancelled`; a message without it
  reads as `interrupted` (engine stopped mid-turn). The JSON adds `answering` (the turn still runs). `ended` null + `answering`
  true: `--no-wait` or `--timeout`; null + false: no message yet. Exit 1 for `failed` and `interrupted`, else 0.
- `chat say` and `chat wait` stop reading at an `approval` event whose request is still pending (`ended` `approval`, `answering`
  true), so one shell can approve and go on: `chat approve`, then `chat wait`. `chat wait` prints the turn from its start each time.
- Approval wait: setting `approval_wait` (default 300 s, capped at 540, below the provider's 600 s of silence; 0 = the old refusal
  at once), passed to the MCP server as `UIAGENT_APPROVAL_WAIT`; `Gate.check` polls the request file every 0.2 s. No answer:
  status `expired`, the agent is told it counts as a no. The engine announces requests during the turn (a watcher thread, every
  0.2 s) and at the end writes each request's final status into its transcript part. `chat cancel` denies a waiting request.
  `gate.decide` now refuses a request that is `used` or `expired` (a trap from notes-chat.md).
- The watcher also saves what was said within half a second (before: after each tool, else at most every 2 s, and only when the
  next event came), so a turn that hangs or an engine that dies keeps its text.
- Messages from a file or stdin: `chat say APP CHAT --file FILE|-`, bytes decoded with `json.detect_encoding` (UTF-8/16/32, BOM or
  not). The server no longer strips a message; only an all-blank one sends the failed run that waits.
- `chat list` without APP lists every app's chats, a Script's too (new route `GET /api/chats`), with `app`, `answering` and
  `ended`; with APP it is unchanged plus those fields. `GET .../chats/<cid>` adds `answering`. New route `GET
  .../chat/events?chat=` (follow; rebuilt from disk after a restart). `POST .../chat {wait: false}` returns at once. The page calls
  none of the new routes, so no parity entry.
- `chat approvals | approve | deny APP CHAT [REQUEST]` and `chat wait` share `author.Author` (`_read`, `decide`); `author wait` added
  for symmetry; `author approve` no longer needs a follow-up "Approved, go on" while the turn waits.
- The page: its Approve click mid-turn is answered in the same turn (`app.js` now sends its "Approved. Go on." only when no turn runs).
  A page reopened while a turn runs doesn't follow it live (it reads the chat file); not needed by this ticket.

Results
- `tests/unit/test_command_chat_turns.py` (fake provider, 17 tests) and `tests/unit/test_command_chat_process.py` (2 tests: `py -3 -m
  uiagent chat ...` as a separate process with its own data folder against the test engine; list, new, change, show, delete and the
  errors, no turn). No LLM call was made.
- Manual: COMMAND REFERENCE `chat` (list, say, wait, approvals, approve, deny) and `author wait`; new section A CONVERSATION BY ID
  with the whole conversation command by command, the JSON shape and the table of endings. Guides: `docs/conversations.md`
  (section "A turn belongs to the engine"), `docs/studio.md`, `docs/app-model/knowledge.md`, `docs/headless.md`, `AGENTS.md`.
- Not done here: the black-box versions on the exe (ticket 09); the provider CLIs' own limit on a tool call that waits was not
  measured (Claude Code's MCP tool timeout and Copilot's are assumed to exceed 300 s; inferred, ticket 10 will see it).
