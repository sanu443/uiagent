# 06: MCP and sessions

**What to build:** Tests that drive apps through the exe's MCP server with a scripted client, and through `call` with sessions. No LLM.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [x] The tools the server lists are the tools the manual lists, and each is called at least once
- [x] Over MCP: start Notepad++, read its tree, type, read it back; the witness agrees
- [x] The same steps work with `call`, with refs kept between commands
- [x] Two sessions on Notepad++ and Eclipse at the same time don't affect each other
- [x] An action above the allowed input policy is refused and the app is unchanged
- [x] A closed app and an unknown session give a clear error and exit 1
- [x] `mcp-config` writes an entry with which the server starts; `report` describes a failed call

## Comments

**2026-12-16, built (branch `exe-blackbox-tests-06`).** Group `mcp`: `tests/blackbox/test_mcp.py`; guide: `docs/blackbox-tests.md` (Groups).
Run: `py -3 -m pytest tests/blackbox --group mcp` (9 tests, 7.5 min; the Eclipse test ~2 min of it).

- The client is `Mcp` in the group's file (JSON lines on the exe's stdio, every answer waited for at most 120 s so a hung server
  fails the test, not the run). The shared fixtures in `tests/blackbox/` are unchanged.
- "The tools the manual lists": both the `call` entries of COMMAND REFERENCE and the table of "The MCP tools"; both must equal
  `tools/list`. Each tool is called once on the demo app, registered in the Box's workspace as `demo` (a `.cmd`, as the
  integration test does). `ui_learn` (needs `UIAGENT_AGENT`) and `ui_note_screen` (needs a screen an Exploration recorded) are
  called and their refusal checked: no LLM in this group.
- Decision, input policy: there are two caps. This PC's (`UIAGENT_MAX_POLICY=no-input`) is checked over MCP on the user's desktop
  with no app attached (nothing shows; the refusal names the variable). On the hidden desktop only `no-input` works and that
  refusal comes first, so on the demo app the test checks `ui_policy mouse`, `ui_act click --policy keyboard` and `double_click`
  are refused, and that the app's tree (names and values) is the same afterwards (each would have opened the About dialog,
  which stays open, so a later read is enough).
- "Don't affect each other": session `npp` types in Notepad++ while session `ecl` opens and closes Eclipse's About dialog,
  commands interleaved; each snapshot shows only its own app, detaching one leaves the other working, a detached session's next
  command exits 1.
- `mcp-config`: the entry is started as a client would (`command` + `args`, its `env` over the caller's), the log goes to the
  `--log` folder, and `report` on that log names the failed `ui_act`, its target, the agent's verdict and what the app showed.
- Bug found by ticket 12, fixed here: `uiagent mcp` answered "parse error" to a first message starting with a UTF-8 BOM (Windows
  PowerShell sends one on redirected stdin under code page 65001). `mcp_server.serve` now skips it. Unit test
  `test_mcp.py::test_a_leading_byte_order_mark_is_skipped`; black-box `test_a_byte_order_mark_before_the_first_message_is_skipped`
  (the older exe in `bb-integration` still answers "parse error", checked by hand). Documented in the manual (`mcp`) and
  `docs/workflow.md`.
- The group's test that must fail: `test_the_client_can_say_no`.
