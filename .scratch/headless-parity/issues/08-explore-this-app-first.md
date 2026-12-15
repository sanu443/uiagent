# 08: "Explore this app first?"

**What to build:** When work starts on an app with no App Model, uiagent asks whether to explore it first. Yes shows the Exploration plan. No lets the agent drive the app through MCP, check each result in the accessibility tree, and turn what worked into a deterministic Script.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 04 (MCP in the background), 05 (Full Script creation from the terminal), 07 (Projects, Exploration and App Model from the terminal)

**Status:** done (2026-12-16)

- [x] At a terminal it is a question; with no one to answer, exit 2 names the two flags that answer it
- [x] An agent using MCP is told the app has no App Model and to ask the user before exploring; it never explores on its own
- [x] The answer is remembered per app and can be changed
- [x] With "no", a real Claude chat on Notepad++ produces a Script draft from actions it tried, and the draft passes a run with no LLM
- [x] An app that already has an App Model is not asked about

## Comments

### 2026-12-16, implementation

The rule is in one place, `uiagent/explore/first.py` (its docstring); design in [explore-first.md](../../../docs/app-model/explore-first.md).

**Decisions**

- **Having an App Model:** its `graph.json` knows at least one State. A stopped Exploration or an imported App Model counts; an
  agent's notes, Scripts, documentation or web research alone do not.
- **Starting work, so asked:** `chat new` and `author new` (not for a chat about an existing Script), and `call ui_start`.
  MCP `ui_start` / `ui_attach` are told in the reply (`app_model`) and not held back; `call ui_attach` likewise.
- **Never asked:** running, testing, saving or importing a Script, existing chats, Projects, `operator`, `python`, `test`.
- The flags are `--explore` and `--no-explore`. Yes prints the plan of a general Exploration (exit 0) and the command itself does
  nothing; `explore start` still runs it. With a remembered yes and still no App Model the command exits 2 (`--no-explore`).
- The answer is kept per app id in `<Studio folder>/explore-first.json`; `explore first APP [yes|no|ask]` shows or changes it, and
  `app forget` drops it. Route: `GET` / `POST /api/apps/<id>/explore-first`.
- An agent records the user's answer with `explore=true|false` on `ui_start` / `ui_attach`. `ui_explore` and `ui_learn` are refused
  until it is yes. As with `new_instance`, nothing can prove that the agent asked.
- `call ui_start --explore` registers an app that only the workspace knows in Studio, with the same id: the engine explores it.
- Studio's page does not ask when it starts a chat; that chat's agent is told to ask.

**Checked**

- Unit tests: `test_command_explore_first.py`, `test_mcp_explore_first.py`.
- `tests/integration/test_explore_first_background.py`, Claude Sonnet, Notepad++ with its own settings folder on the hidden desktop:
  exit 2, then `--no-explore`; the chat tried the steps and gave a draft; after Notepad++ was closed, a Test run of the
  draft with another text passed with no LLM. Passed before and after merging ticket 06.
- On the merged code also `test_mcp_background.py` with both Claude chats (ticket 04's open point) and `test_call.py` (ticket 03's).
  `test_call.py` now uses a Notepad++ of its own. `%APPDATA%\Notepad++` was the same afterwards.

**Not verified**

- The typed answer at a real console: the unit test fakes the terminal.
- That a real agent with no remembered answer does ask the user: only the texts and the refusals were checked.
- The built exe.

**Found, not changed**

- Outside a Studio chat, `ui_learn` and `ui_capability` use the App Model folder named after the process, not the registered app's
  folder. What `ui_learn` finds there does not count as the app's App Model.
- `test_demo_app.py` fails now and then on the user's desktop with UIA COM errors, also on the integration branch without this ticket.
