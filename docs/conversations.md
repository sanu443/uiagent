# Conversations by commands

Read this before changing `uiagent/commands/chat.py` or `uiagent/studio/author.py`, or to talk to Studio's agent without its page.
How a chat is stored, resumed and condensed, and how a Script draft is taken from an answer: [studio.md](studio.md#script-chats).
The engine they talk to, `--json` and the exit codes: [commands.md](commands.md).

## Two ways

- **`uiagent chat`** names the app and the chat in every call, so several can be worked on at once. `chat cancel` is for another
  terminal: it says whether an answer was in progress.
- **`uiagent author`** remembers one chat between calls and adds the Test run, Publish and Approvals of its Script.

They share the code of a turn and a Test run (`author.Author`). Approval requests of a `chat say` are answered with
`author use CHAT --app APP`, then `author approve`.

## The Author client

`studio/author.py` (`py -m uiagent author …`) lets an agent such as Claude Code play the Author, headless,
one person-like turn per call, through the same routes the page uses. It is how the agent-authored-scripts
spec proves the whole path end to end. It starts the engine itself when none is running:

```powershell
py -m uiagent author apps                             # registered apps;  projects APP  (* = playground)
py -m uiagent author new eclipse --playground --provider copilot   # a Script chat on the Sandbox Project
py -m uiagent author say "Make a Java project called ScriptDemo"   # streamed answer, tool lines, draft / approval
py -m uiagent author approve                          # or deny; `approvals` lists the pending ones
py -m uiagent author script                           # steps in plain words, revision, published; --code: Python
py -m uiagent author test-run --param name=Demo       # each step, expected vs found on a failure
py -m uiagent author say ""                           # a failed Test run waits in the chat: this sends it on
py -m uiagent author publish
```

The client remembers the app, chat and Script in `author.json` in the Studio folder (`--state` to change it), so
each call continues the same conversation; `use CHAT --app APP` resumes an older chat. `--json` after any command
prints its result as one object (`say`: `text`, `script`, `approvals`, `events`; `test-run`: `steps`, `done`,
`repair_chat`). Exit codes: 0 done, 1
failed (a failed Test run, an HTTP error), 2 Studio asks the Author first (dangerous steps → `--confirm`, no
playground or a real Project → `--real`, another Project open → `--switch open|restart|here`). A tool line shows the tool's input even when the
provider sends it only with the call's first event (Copilot's ACP). The rule for a
fair test: say only what a person would say (the task, answers, corrections); never paste selectors or a Script.

Tests: `tests/unit/test_command_chat.py`, `tests/unit/test_studio_author.py`.
