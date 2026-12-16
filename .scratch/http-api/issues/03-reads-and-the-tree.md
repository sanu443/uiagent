# 03: Reads and the tree through sessions, with UIA's own timeouts

**What to build:** Routes for windows, snapshot, find, describe, menu and the tree (one read, and a watch as a long operation), served by the warm session processes of ticket 02, never by a new process per read; UIA's connection and transaction timeouts set so a hung provider can't hang a reader.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** 01, 02

**Status:** done (merged into http-api)

- [x] The session process (ticket 02) gains the read operations it lacks, `tree` above all (no MCP tool returns the tree JSON today); routes for `windows`, `snapshot`, `find`, `describe`, `menu`, `tree` answer through a session; JSON equal to the matching command's `--json` (unit test on the fake UIA)
- [x] A read without a session names the app; the engine opens (or reuses) a session for it on the right desktop and keeps it warm. No process is started per read: a unit test counts process starts across repeated reads
- [x] `IUIAutomation2` `ConnectionTimeout` / `TransactionTimeout` set where the UIA client is created (`uiagent/_uia.py`), values documented and overridable; measured on a deliberately unresponsive app (the demo app blocked in a handler) that a read fails with a documented error in bounded time instead of hanging. If Windows ignores them for a case, say which, and the session kill (ticket 02) stays the fallback
- [x] The tree watch is a long operation (contract in `docs/api.md`, ticket 06 defines it if it lands first, else you do): start → id; events resumable by index; cancel; ends when the app ends. One event per change with time and tree
- [x] Background (hidden desktop) and password masking hold through the routes
- [x] Documented: `docs/tree.md`, `docs/terminal.md`, `docs/limitations.md` (timeouts), `docs/api.md`, file map, test map, the manual's API section

## Comments

Built on branch `http-api-03` (decisions taken without the user, as RULES.md asks):

- **One answer for both sides**: `uiagent/reads.py` `read(session, what, args)` is what the reading commands print and what
  the session's new op `read` returns. The reading commands had no `--json` (only `describe`, `menu`, `tree` printed JSON):
  `windows`, `snapshot`, `find`, `describe`, `menu` gained `--json`, so "equal to the command's `--json`" is literal
  (`snapshot` -> `{snapshot: text}`). `tree`'s route result is its line.
- **Routes**: `POST /api/sessions/<name>/read/<what>` (in a named session, its refs; via `relay.route`) and
  `POST /api/read/<what>` naming the app (`window` / `process` / `pid`, `background`). POST, not GET: a read may start a
  process. The latter reuses or opens a **read session** `read-<app>-<user|bg>-<hex>` (idle 30 min) per app and desktop;
  `windows` uses any read session on that desktop, else one with no app (`sessions.ensure`; `serve` now keeps a session
  whose first message is a read). Read sessions are separate from the user's named sessions, so a Witness doesn't queue
  behind the driver's actions. The attach wait is `wait_window`, since `wait: false` is the long operations' "answer at once".
- **Timeouts**: pywinauto's client is `CUIAutomation`, which has no IUIAutomation2; `_uia.py` replaces it by a
  `CUIAutomation8` client at import (connection 2 s, transaction 10 s; `UIAGENT_UIA_*_TIMEOUT`). Measured on the demo app
  blocked in a handler (`demo_app.ps1 -HangAfter`): Windows does honour the transaction timeout (10.0 s vs 20.0 s), but
  then returns **a shortened tree with no error**, not a failure. So every read also checks the app's windows with
  `SendMessageTimeout(WM_NULL, SMTO_ABORTIFHUNG)` before and after and raises `NotAnswering` ("does not answer"): 2.0 s on
  the first read of a hung app, 0.0 s once Windows marks it hung (`tests/integration/test_hung_app.py`, passing).
  Actions and tool calls don't check yet (ticket 10's read path); they rely on the transaction timeout and the session kill.
- **Watch**: built on ticket 06's `operations.py` (merged before it): kind `watch`, `POST /api/read/tree/watch`; the engine
  asks the read session's op `tree_changed` with the digest of the last tree sent, so an unchanged tree costs a small
  message; `tree` events, then `done {reason: closed|time|cancelled|ended, trees, reads, unreadable}`.
- **Found on the way**: a call that came in just as a session ended waited for its whole timeout (the listener accepted it
  after the loop had stopped); `sessions._ask` now checks the record while it waits.
- Proven on the real hidden desktop with a real engine (scratch smoke, not a suite test): demo app, `POST /api/read/tree`
  0.8 s for the first read (session start), 0.13 s after; `find`; the watch; no password in the answers; the read session
  ended with the app. The black-box group comes with tickets 05/07.
- `IUIAutomation2.AutoSetFocus` is true by default (as before); whether false keeps pattern calls from moving focus is worth
  a measurement (docs/limitations.md, "A hung app").

