# 01: Headless Author client over Studio's HTTP API

**What to build:** A small command-line client (standard library only) that lets Claude Code act as the Author with no browser, one person-like turn at a time: `new chat` (for an app, optionally on its playground Project), `say "<text>"` (prints the streamed answer, one line per tool call, any Script draft or `script_error`, any Approval request), `approve` / `deny`, `test-run` (prints the step events, expected vs found), `publish`, `show script`. It remembers the current chat between calls. It uses only the routes the Studio page uses; if the Author needs a route that is missing, the route is added to the API and the page uses it too.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-15)

- [x] Unit tests drive the client against Studio's HTTP API with the fake provider and the fake Script app: a chat that yields a Script draft, an Approval round trip, a Test run with a failing step, Publish
- [x] A real Studio on Eclipse: `new chat` + `say` gets a streamed answer from the Copilot provider (smoke check, written in the ticket's comments)
- [x] The client has a row in uiagent's file map, and the Studio guide has a section on how to drive Studio headlessly
- [x] Full unit suite still passes

## Comments

2026-12-15, smoke check on the real Studio: `py -m uiagent studio --no-window --port 8771`, then `author new eclipse-sample --provider copilot` and `author say "Just look, don't change anything: which Eclipse window is open right now, and which views does it show?"`. The Copilot provider streamed its answer through the client, tool calls one line each (`ui_windows`, a failed `ui_snapshot` before `ui_attach`, then `ui_snapshot`), and named the window `eclipse-ws - Eclipse IDE` with Package Explorer, Outline and Problems. Copilot's ACP tool events carry no input, so tool lines show `{}`.

No new route was needed: the client uses `/api/state`, `.../projects`, `.../chats`, `.../chat`, `.../approvals`, `.../scripts/<sid>` (+ `/code`, `/run`, `/publish`), all of which the page already calls.
