# 07: The manual is the API's manual; coverage tests

**What to build:** Restructure AGENT_MANUAL.md around the API (CLI secondary), replace the parity test with route coverage, and add the black-box route coverage gate.

Shared decisions: [spec](../spec.md).

**Blocked by:** 02, 03, 05, 06

**Status:** done (merged into http-api)

- [x] `AGENT_MANUAL.md`: purpose and task table → finding/starting the engine → contract (errors, questions, streams) → API reference by task, an example per route (PowerShell `Invoke-RestMethod` and Python `urllib`) → MCP tools → CLI (secondary). `client.py` documented as a usable helper; `Session` for in-process driving
- [x] `tests/unit/test_parity.py` replaced: every route the page calls and every route the engine serves is in the manual's API reference (exceptions few, each with a reason)
- [x] `tests/unit/test_manual.py` still checks commands and MCP tools, and now the API reference's structure
- [x] A black-box test lists each documented route without a black-box test and fails; exceptions few, each with a reason
- [x] `docs/manual.md`, `docs/api.md`, `docs/headless.md`, `uiagent/AGENTS.md` and README agree; `test_docs.py` passes

## Comments

Built on `http-api-07` (unit suite 1072 passed; black-box groups coverage, sessions, studio, chats, authoring, mcp, suite: 37 passed on the exe of the last commit).

- **Manual.** AGENT_MANUAL.md is API-first: purpose and WHAT TO READ, RULES (a 409 is a question), HOW IT WORKS, GET IT, CHECK THE VERSION, THE ENGINE: FIND OR START IT, THE CONTRACT (with the helper `api` in PowerShell and `api()` / `events()` in Python urllib, both tried on a real engine), API REFERENCE (13 task groups, every route: line `METHOD /api/path {body}`, what it does, an `api ...` example), MCP TOOLS, then the command line. The Python helper is shown once and maps 1:1 to the PowerShell examples, rather than doubling ~100 examples. `client.Client` and `session.Session` are named for a source checkout. Ticket 10 is covered (`changes: false`, `UIAGENT_UIA_AUTO_SET_FOCUS`, a hung app refused).
- **Route coverage (unit).** `test_parity.py` became `test_api_reference.py`. The served routes come from the dispatch functions' AST (`routes.DISPATCH`: one row per route module, with its prefix); a moved dispatch function fails as "unreadable" instead of passing. It needs no exceptions: every page and served route is documented, and each documented route uses only served words and methods. `routes.command_routes` is left unused.
- **Black-box coverage.** `tests/blackbox/test_coverage.py` scans the black-box tests' calls (AST; `run_script` / `run_python` / `run_file` count as the run route and the operation's events and state) against the API REFERENCE. `NEVER` names the routes left out, each with its reason: the native pickers (a window), `reveal` (Explorer), and Copilot login/token/logout/install (a real account or download). The bb-09 Author-client, Copilot-chat and call-every-tool tests were not ported: coverage did not need them.
- **New black-box tests:** `test_sessions.py` (two sessions on two demo windows at once, a 504 and a kill mid-call, the other session still answering; reads naming the app; the tree watch as a long operation), plus routes added to studio, authoring, chats.
- **Fixes found on the way:** `POST .../sets` and `.../values` refuse an unknown Parameter name or a checkbox value such as "maybe" with 400 (05; test first). `/api/read/*` naming an app now answers its `session` record, as documented. A JSON read refused by Windows while the file is replaced tries again for up to 1 s (chat events right after a cancel answered 404 "id" in about 1 run in 2). `Box.launch` gave two demo apps the same pid.
- `server.py`'s docstring route list is replaced by a pointer to the API REFERENCE, so the list lives in one place.
