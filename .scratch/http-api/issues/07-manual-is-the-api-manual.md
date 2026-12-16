# 07: The manual is the API's manual; coverage tests

**What to build:** Restructure AGENT_MANUAL.md around the API (CLI secondary), replace the parity test with route coverage, and add the black-box route coverage gate.

Shared decisions: [spec](../spec.md).

**Blocked by:** 02, 03, 05, 06

**Status:** ready-for-agent

- [ ] `AGENT_MANUAL.md`: purpose and task table → finding/starting the engine → contract (errors, questions, streams) → API reference by task, an example per route (PowerShell `Invoke-RestMethod` and Python `urllib`) → MCP tools → CLI (secondary). `client.py` documented as a usable helper; `Session` for in-process driving
- [ ] `tests/unit/test_parity.py` replaced: every route the page calls and every route the engine serves is in the manual's API reference (exceptions few, each with a reason)
- [ ] `tests/unit/test_manual.py` still checks commands and MCP tools, and now the API reference's structure
- [ ] A black-box test lists each documented route without a black-box test and fails; exceptions few, each with a reason
- [ ] `docs/manual.md`, `docs/api.md`, `docs/headless.md`, `uiagent/AGENTS.md` and README agree; `test_docs.py` passes
