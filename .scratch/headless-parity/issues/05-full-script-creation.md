# 05: Full Script creation from the terminal

**What to build:** The whole Author flow without the GUI: manage chats, talk to the agent, stop an answer, see drafts, edit and save a Script, set Parameters and Parameter files, compare and roll back Revisions, Test run, repair and Publish.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 02 (The engine starts itself, plus the parity test)

**Status:** done (2026-12-15)

- [x] Chats can be listed, read, renamed, changed (provider, model, tools), cancelled, reset and deleted by command
- [x] A Script can be created or saved from a JSON file without an LLM, then read, shown as Python and deleted
- [x] Revisions can be listed, shown, compared, rolled back and published
- [x] Author Parameter files can be listed, created, changed, renamed, made default and deleted
- [x] A failed Test run can be sent to repair, and the repaired Script still needs a passing run before Publish
- [x] Tests cover the flow with the fake provider; one real Claude chat is recorded in Comments
- [x] These routes are gone from the parity test's missing list

## Comments

### Command groups (for tickets 06 and 07)

- `params` (`commands/params.py`): Parameter files of both scopes: `list`, `create [--scope author|operator]`,
  `change SCOPE/ID`, `delete SCOPE/ID`. All `/sets` routes are done here.
- `chat` (`commands/chat.py`): Studio's chats, with the app and chat named in each call.
- `script` (`commands/script.py`): authoring one step-list Script, its revisions, Publish, Test run and repair, and
  `script list` (`GET /api/apps/{}/scripts`, so that line leaves ticket 06's list).
- Left to ticket 06, in a group of its own: normal and published runs, preview, form, run history, export, import,
  Python Scripts.
- `commands.read_json(path, what)`: a JSON object from a file or stdin (`-`), with or without a BOM. `commands.pairs`:
  `--param NAME=VALUE ...` as a dict. `studio.author.test_run_options` + `Author.test_run`: a Test run from any group.

### Decisions

- `chat`, `script` and `params` name the app and the chat or Script in every call; `author` still remembers one chat.
  Both use the same code for a turn and a Test run. `author test-run` gained `--set SCOPE/ID`.
- `params` refuses names the Script doesn't have (the API drops them silently). `--default` sets the default of the file's
  own scope; `--default-here` is this PC's choice, which wins, and the command says so when it hides the Author's.
- `chat change --provider` without `--model` takes that provider's model from the settings.
- `POST .../chat/cancel` now also answers `running`: whether an answer was in progress.
- `script repair` without an App Model on this PC is a failure (exit 1), not a question: no flag answers it.

### Fixed on the way

- `author test-run` named the failed step one too low ("FAILED at step 4" under a failed step 5). In JSON `failed_step`
  still counts from 0, as in the API.
- A turn that ended in an error crashed `author say` with a TypeError (`Failed(text, **data)` with a `text` in the data).

### Checked

- Unit tests with the fake provider and fake app: `test_command_chat.py`, `test_command_script.py`,
  `test_command_params.py`. `parity_missing/05-script-creation.txt` is gone, and the line for `GET .../scripts` in 06's.
- A real Claude chat (haiku, no tools, own data folder, from source, a made-up app that was never started): `chat new`,
  `chat say` made revision 1 in 8.6 s, a second message made revision 2, `script compare`, `script publish`; `chat cancel`
  from a second process stopped a long answer (Claude ends it as `error_during_execution`, so that `say` exits 1), the next
  message was answered normally, `chat delete`.

### Not verified

- No Test run or repair on a real app, and no Copilot chat. The commands were not run from a built exe.

### Found, not changed

- The turn in progress holds its own copy of the chat: a rename or a delete of that chat during the turn is overwritten
  when the turn saves. The page has the same gap. Cancel the answer first.
- A rollback to an agent's unproven repair, or saving its JSON by hand, makes an ordinary revision, which Publish accepts
  without a passing run. The same is true in the page.
