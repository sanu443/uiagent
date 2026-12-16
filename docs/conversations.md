# Conversations by commands

Read this before changing `uiagent/commands/chat.py`, `uiagent/studio/author.py`, `uiagent/studio/turns.py` or how a chat
turn runs in `uiagent/studio/server.py`, or to talk to Studio's agent without its page.
How a chat is stored, resumed and condensed, and how a Script draft is taken from an answer: [studio.md](studio.md#script-chats).
The engine they talk to, `--json` and the exit codes: [commands.md](commands.md).

## Two ways

- **`uiagent chat`** names the app and the chat in every call, so several can be worked on at once: `list` (without an
  app: every app's chats, a Script's too, with `answering` and how the last turn `ended`), `say` (text, `--file FILE`
  or `--file -` for stdin, `--no-wait`), `wait [--timeout S]`, `approvals`, `approve`, `deny`, `cancel`. The manual's
  A CONVERSATION BY ID shows a whole conversation command by command with its JSON; keep it in step.
- **`uiagent author`** remembers one chat between calls and adds the Test run, Publish and Approvals of its Script.

They share the code of a turn, its Approvals and a Test run (`author.Author`: `say`, `wait`, `_read`, `approvals`,
`decide`; `chat.py` builds one per call with the named app and chat). `author.message_text` reads a message from a file
or stdin as bytes and decodes UTF-8/16/32 with or without a BOM (`json.detect_encoding`); the server keeps a message
as given (only an all-blank one sends the failed run that waits).

## A turn belongs to the engine

`studio/turns.py`, used by `server.Handler._chat`. A `Turn` is a long operation of the engine (`kind` turn,
[api.md](api.md#long-operations)): `wait: false` answers `{ok, chat, id}`, and `GET /api/operations/<id>` (state `done`,
`failed` or `cancelled`, result `{ended, stats}`), `.../events?after=N` and `.../cancel` work on it too.

- `POST .../chat` registers the turn and refuses a second one in one locked step (`Conversations.begin` → `turns.Busy`,
  HTTP 400, exit 1), prepares the chat (`_prepare`: errors before anything is saved), then runs `_turn` in its own
  thread. Every event goes into the `Turn`'s buffer; the request follows it (`Turn.follow`) unless `wait` is false. A
  reader that goes away only stops reading. `chat cancel` (and the page's Stop) cancels the turn: `cancelled`, and the
  hooks `_chat` registered deny a waiting Approval and cancel the provider.
- `GET .../chat/events?chat=&after=N` (`chat wait`) follows the held turn from its start (or after its N-th event; the
  frames carry `id:`); after an engine restart there is none, and `turns.replay` rebuilds the last turn from the chat file.
- What was said reaches the chat file within half a second (the turn's watcher thread), so a killed engine loses
  nothing; the assistant message's `ended` (`answered`, `approval`, `failed`, `cancelled`) is written at the end, and a
  message without it reads as `interrupted` (`turns.ending`).
- `Conversations` never closes the CLI process of a chat that is answering when it evicts the oldest of its four.

**Approvals in a turn.** The chat's MCP server gets `UIAGENT_APPROVAL_WAIT` (`approvals.approval_wait`, setting
`approval_wait`, default 300 s, at most 540, below the provider's 600 s of silence). `explore/gate.py` `Gate.check`
then writes the request and waits for its answer (`_await`): approved runs the action, denied refuses it, no answer
counts as a no (`expired`). While the turn runs, the watcher calls `approvals.announce` every 0.2 s, so the request is
an `approval` event at once. The client (`Author._read`) stops reading at an `approval` whose request is still pending:
`ended` `approval`, `answering` true; `chat approve` and `chat wait` continue. At the end `approvals.settle` writes each
request's final status into its transcript part. `gate.decide` refuses a request that is `used` or `expired`.

The result of `say` and `wait` (`Author._read`): `chat`, `ended` (None: still answering, or no message yet),
`answering`, `text` (the whole turn), `script` (the draft saved), `approvals` (the chat's open requests now), `events`
(all but text). `failed` and `interrupted` exit 1.

## The Author client

`studio/author.py` (`py -m uiagent author …`) lets an agent such as Claude Code play the Author, headless,
one person-like turn per call, through the same routes the page uses. It is how the agent-authored-scripts
spec proves the whole path end to end. It starts the engine itself when none is running:

```powershell
py -m uiagent author apps                             # registered apps;  projects APP  (* = playground)
py -m uiagent author new eclipse --playground --provider copilot   # a Script chat on the Sandbox Project
py -m uiagent author say "Make a Java project called ScriptDemo"   # streamed answer, tool lines, draft / approval
py -m uiagent author approve                          # or deny; `approvals` lists the pending ones
py -m uiagent author wait                             # the rest of the turn, after the Approval
py -m uiagent author script                           # steps in plain words, revision, published; --code: Python
py -m uiagent author test-run --param name=Demo       # each step, expected vs found on a failure
py -m uiagent author say ""                           # a failed Test run waits in the chat: this sends it on
py -m uiagent author publish
```

The client remembers the app, chat and Script in `author.json` in the Studio folder (`--state` to change it), so
each call continues the same conversation; `use CHAT --app APP` resumes an older chat. `--json` after any command
prints its result as one object (`say`, `wait`: as above; `test-run`: `steps`, `done`,
`repair_chat`). Exit codes: 0 done, 1
failed (a failed Test run, an HTTP error), 2 Studio asks the Author first (dangerous steps → `--confirm`, no
playground or a real Project → `--real`, another Project open → `--switch open|restart|here`). A tool line shows the tool's input even when the
provider sends it only with the call's first event (Copilot's ACP). The rule for a
fair test: say only what a person would say (the task, answers, corrections); never paste selectors or a Script.

Tests: `tests/unit/test_command_chat.py`, `tests/unit/test_studio_author.py`; turns, waiting, Approvals by chat id,
messages from a file or stdin, the busy refusal, the stored ending and the restart: `tests/unit/test_command_chat_turns.py`
(fake provider); the commands from another process with their own data folder (no turn):
`tests/unit/test_command_chat_process.py`, which ticket 09 of exe-blackbox-tests moves into the black-box suite.
