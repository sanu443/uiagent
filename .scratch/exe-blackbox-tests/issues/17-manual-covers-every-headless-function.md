# 17: The manual covers every headless function

**What to build:** `AGENT_MANUAL.md` describes every command, option and MCP tool of the exe that ships, and a test keeps it so. The docs route to all the work of this spec by progressive disclosure.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** None (can start immediately). Tickets that add commands later (03, 08, 13, 15, 16) must keep this test passing.

**Status:** ready-for-agent

- [x] A unit test lists every subcommand and option the CLI parser knows and every tool the MCP server lists, and fails for each one the manual doesn't name, with the missing names; exceptions are few and each has a reason
- [x] Every command group the manual misses today is documented with its purpose, options, exit codes and an example; each MCP tool with its arguments
- [x] The manual opens with the application's purpose and the task table (ticket 02); every row leads to a heading that exists
- [x] The work of tickets 01 and 02 is documented where it belongs (wait states refused on import, `script.opened`, Capability checks with unknown keys, `no-input`), each fact in one place
- [x] From the repo's root `AGENTS.md`, each behaviour of this spec is reached in at most three reads, by the route root → `uiagent/AGENTS.md` → guide → code; the routing pages only route

## Comments

### 2026-12-16, built on `exe-blackbox-tests-17`

Decisions
- The coverage test stays `tests/unit/test_manual.py`, which already read the parsers at test time; added: every tool of
  `mcp_server.TOOLS` (read at test time) must be named in the manual's "The MCP tools" and have a `call` entry naming each of its
  arguments (`mcp_problems`); every COMMAND REFERENCE section opens with a paragraph on what its group is for, exit codes after it;
  an option hidden from `--help` fails unless `HIDDEN` gives a reason (`hidden_problems`). Each check has a test that must fail on a
  made-up gap.
- Exceptions, each with its reason in the test: `SHARED` (`--json`, `--url`), `CALL` (`--args`, `--session`, `--background`),
  `INTERNAL` (`session serve`), `HIDDEN` (`studio --auto`, only the engine uses it).
- No command or option was missing from the manual: the old test held that already. Missing were the purpose of each group and
  nine MCP tools in "The MCP tools" (`ui_recipe_*`, `ui_explore`, `ui_park`, `ui_capability`, `ui_learn`, `ui_note_*`). That section
  is now a table of all tools by purpose and says how a `call` option maps to an MCP argument; the arguments stay in `call` only.
- WHAT TO READ got two rows (MCP tools, signing an LLM CLI in). Ticket 01's rule is now in the manual's SCRIPTS (refused on save
  and on import, an old Script still opens and fails at that check) and in `docs/studio.md` (Scripts), with a link to Practice for
  Capabilities. `no-input` was already documented by ticket 02.
- New guide `docs/manual.md`: the manual's structure, where a new command or tool goes, the test and its exceptions. Linked from
  `uiagent/AGENTS.md`, `docs/headless.md`, `docs/commands.md`, `docs/release.md`; `test_docs.py` requires it in the headless page.
- Route: the home repo's root `AGENTS.md` row for uiagent now names the headless command line and the manual (outside git: it is
  not in this branch). The file map row of `practice.py` points to the check rule, so Capability checks are three reads away.
- For tickets 03, 08, 13, 15, 16: a new group needs its own COMMAND REFERENCE section (purpose paragraph, exit codes, usage block
  with an example); a new MCP tool needs a `call` entry and a row in "The MCP tools". See `docs/manual.md`.
