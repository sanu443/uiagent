# 02: The engine starts itself, plus the parity test

**What to build:** A command that needs Studio's engine starts it without a window, or uses the running one. Apps (list, find program, add, change, forget, load sample), settings, provider sign-in state, login, token, logout and models all have commands.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-15)

- [x] With no Studio running, one command registers Notepad++ and a second lists it
- [x] The engine can be shown, started and stopped by command; stopping never ends an engine the user's Studio window is using without asking
- [x] Every command offers JSON output and the same exit codes: 0 done, 1 failed, 2 a question to answer
- [x] Provider login opens its console on the user's desktop, even if the engine is in the background
- [x] Tokens are read from stdin or the environment, never echoed or logged
- [x] The parity test finds every route the page calls and fails on one with neither a command nor an entry in the list of missing commands
- [x] Existing `author` commands keep working and no longer need Studio started by hand

## Comments

### The interface for tickets 05, 06 and 07

Documented in `uiagent/commands/__init__.py`; `commands/app.py` is the example to copy.

- **A command group is one module**, `uiagent/commands/<group>.py`, found by its file name (`uiagent <group> ...`).
  Nothing else registers it, `__main__.py` included. A module named like an existing subcommand (`run`, `test`,
  `windows`, ...) would shadow it, so pick another name.
- `register(group)`: `c = group.command("list", handler, "help")` returns an argparse parser; `--json` and `--url` are added.
- `handler(ctx, a) -> dict`: `ctx.say(...)` prints text at once (silent with `--json`); the returned dict is the JSON
  answer (`"ok": true` is added). `raise Failed(text, **data)` is exit 1. `raise Question(text, "--flag", **data)` is
  exit 2. An unhandled `ApiError` becomes 1, or 2 for a 409, without a flag: translate the 409s you know.
  Wrong usage exits 1, because 2 means a question.
- `ctx.api` (`studio/client.py`): `get`, `post(body=)`, `delete`, `download` (bytes), `upload(data=)`,
  `stream(body=, on_event=)` (POST events), `follow(on_event=)` (GET events). The engine starts at the first request.
- **Always pass the route as a literal template**: `ctx.api.get("/api/apps/{}/projects", app)`. There is no mapping
  table: the parity test reads these templates from `uiagent/commands/*.py` and `studio/author.py`.
- **Missing list**: `tests/unit/parity_missing/05-*.txt`, `06-*.txt`, `07-*.txt`. Delete a line when its command exists
  (the test fails until you do), and the file when it is empty. The `/sets` routes are in 05 only; whoever adds them
  first deletes them. `GET /api/apps/{}/scripts` is in 06.
- Tests: `commandline.Cli(studio.base, capsys)`; `cli("app", "list")` gives (code, out, err), `cli.json(...)` (code, data).
- `author` keeps its own parser and state file; its handlers return dicts and raise the same exceptions.

### Decisions

- One engine per data folder, held by a lock. `uiagent studio` while one runs opens its window on that engine; with
  another `--port` it exits 1. For a second Studio set `UIAGENT_STUDIO_DIR`.
- `engine stop` asks (exit 2, `--force`) while a Studio page is open (it holds `/api/engine` as an EventSource), or when
  a person started that engine. It does not ask for a run or chat that another command has in progress.
- An engine started by a command inherits the caller's Win32 desktop. Starting it on the hidden desktop is left to
  tickets 04 and 06 (`studio/engine.py`, `_spawn`).
- `app add` starts no web research or Survey unless `--research` is given; the page always asks for it.
- The exit codes of `test`, `run-script` and the other older commands are unchanged (there 2 is "not found").
- A Studio from before this change is not recognised as an engine: a new one starts on a free port beside it.

### Checked

- Unit tests with fake providers and fake `claude` / `copilot` programs; `test_engine.py` runs real engine processes.
- Live, once, with throwaway code and a fake `claude`: engine started on a separate Win32 desktop, `provider login claude`
  opened its console on `Default`. A headless Edge page counted as one window, still after 20 s; `engine stop` then
  exited 2, and 0 once Edge was closed.
- Built exe with its own data folder: `app add "Notepad++"` started the engine and found the program, later commands
  used it, `engine stop` ended it, no process left. `provider status claude` read the real sign-in state (read only).

### Not verified

- No real login, token or logout was done. `provider status copilot --deep` and `provider models copilot` open a real
  Copilot session and were not run.

### Found, not changed

- Exporting the App Model of the bundled Eclipse sample answers 404 "state" (`GET .../model/export` after
  `app sample`). Ticket 07 will meet it.
