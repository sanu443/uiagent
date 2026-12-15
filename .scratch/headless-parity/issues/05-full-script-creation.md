# 05: Full Script creation from the terminal

**What to build:** The whole Author flow without the GUI: manage chats, talk to the agent, stop an answer, see drafts, edit and save a Script, set Parameters and Parameter files, compare and roll back Revisions, Test run, repair and Publish.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 02 (The engine starts itself, plus the parity test)

**Status:** ready-for-agent

- [ ] Chats can be listed, read, renamed, changed (provider, model, tools), cancelled, reset and deleted by command
- [ ] A Script can be created or saved from a JSON file without an LLM, then read, shown as Python and deleted
- [ ] Revisions can be listed, shown, compared, rolled back and published
- [ ] Author Parameter files can be listed, created, changed, renamed, made default and deleted
- [ ] A failed Test run can be sent to repair, and the repaired Script still needs a passing run before Publish
- [ ] Tests cover the flow with the fake provider; one real Claude chat is recorded in Comments
- [ ] These routes are gone from the parity test's missing list

## Comments

### Command groups (for tickets 06 and 07)

- `params` (`commands/params.py`): Parameter files of both scopes: `list`, `create [--scope author|operator]`,
  `change SCOPE/ID`, `delete SCOPE/ID`. All `/sets` routes are done here.
- `chat` (`commands/chat.py`): Studio's chats, with the app and chat named in each call.
- `script` (`commands/script.py`): authoring one step-list Script, its revisions, Publish, Test run and repair, and
  `script list` (`GET /api/apps/{}/scripts`, so that line leaves ticket 06's list).
- Left to ticket 06, in a group of its own: normal and published runs, preview, form, run history, export, import,
  Python Scripts.
- `commands.read_json(path, what)`: a JSON object from a file or stdin (`-`), with or without a BOM.
