# 02: One meaning of "headless"

**What to build:** "Headless" means using uiagent without Studio's page, everywhere. The lowest input policy is called `no-input`, and the docs route from a short page to focused guides.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01 (One baseline)

**Status:** ready-for-agent

- [x] `no-input` works in every place that takes a policy: tools, commands, `UIAGENT_MAX_POLICY`, saved Scripts and recipes
- [x] The old value `headless` still works in all of them, and the current policy is always shown as `no-input`
- [x] Docs, tool descriptions, the model's instructions and the manual use Headless, Background run and Input policy as the glossary defines them; historical run reports stay as they are
- [x] A short headless guide says what it is and routes to commands, sessions, Background runs, conversations, MCP and run logs; the run log has a guide of its own
- [x] The manual starts with a table from task to section
- [x] An ADR records why the command line is the public interface and the HTTP API is internal
- [x] From the root instructions each of these topics is reached in at most three reads, and no link is broken

## Comments

### 2026-12-16, built on `exe-blackbox-tests-02`

Decisions
- One reader: `actions.policy_name` (any case, `headless` -> `no-input`, an unknown name is a `PolicyRefused`). `check_cap`, `allows`,
  `lower_cap` (the session process's cap), `Session`, `ui_policy` and `call --policy` go through it.
- **An unknown `UIAGENT_MAX_POLICY` fails closed**: only `no-input` is allowed, and the refusal names the bad value and the three good
  ones. Before, it was no cap at all.
- Tool schemas and `--help` list only the three current names. The old one is still accepted by the server, `--policy` and `--args`. An MCP
  client that checks arguments against the schema itself could refuse `headless`; not seen, not tested.
- Step-list Scripts have no policy field (the Backend always uses `no-input`), so "saved Scripts and recipes" is recipes (whole and
  per step) and `ui_batch` steps.
- An exe from before this change ignores `UIAGENT_MAX_POLICY=no-input`, so there it is no cap. The manual (ENVIRONMENT) and the README say
  to keep `headless` for such builds.
- The module `uiagent/headless.py` (`test`, `report`, `mcp-config`) keeps its name: these commands are headless in the glossary's sense.
- `docs/headless.md` is now the routing page, its old text is `docs/run-log.md`. New: `docs/commands.md` and `docs/conversations.md`, both
  moved out of `docs/studio.md`. ADR 0004: the command line is the public interface.
- The manual opens with its purpose, then WHAT TO READ (the old table of SYNOPSIS, extended); NAME is part of the opening.
- `.scratch/**`, run reports and saved chats are unchanged.

Results
- `py -3 -m pytest tests/unit -q`: 853 passed. New: `test_docs.py` (links, three reads), more in `test_policy_cap.py`,
  `test_command_call.py`, `test_manual.py`.
- On a hidden desktop of its own, from source, with the demo app: `test_call.py -k demo` 1 passed; `test_mcp_background.py` 3 passed, 2 skipped
  (they need a chat). By hand with both names: `call ui_policy`, `ui_act --policy`, a recipe, and an MCP server capped by
  `no-input`, `headless` and an unknown value.
- Not run: the built exe, Eclipse, Excel, and the cap on a real app on the visible desktop (unit tests cover it over a real session pipe).
