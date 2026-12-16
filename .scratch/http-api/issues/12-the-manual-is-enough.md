# 12: The manual is enough on its own

**What to build:** Close the gaps found when an agent planned a Notepad++ and a vFlash flow from `AGENT_MANUAL.md` alone ([../manual-gaps.md](../manual-gaps.md): 9 blockers, 19 slow-downs, 9 nits). Where a gap is a missing route or field, build it (test first); where it is missing text, write it.

Shared decisions: [spec](../spec.md). Goal from the user (2026-12-16): an agent with only the manual can drive the headless application to automate flows in GUIs such as vFlash or Notepad++.

**Blocked by:** 11 (background routes, the tests off the CLI, manual edits)

**Status:** done (merged into http-api)

- [x] Every blocker fixed: app registration over HTTP with its id and `model_dir` (and the app's profile writable or documented), a `background` choice for runs/jobs through the API (or a documented single way), following a long run from a shell that times out (operation state shows the current step; a polling recipe; PS 5.1 timeouts), Script steps for a long busy action (largest step timeout, a busy app during `wait`, cancel during a wait), the danger question consistent across routes, the chat flow's result over HTTP (Script id, `ended`)
- [x] Every slow-down fixed or answered in the manual; nits where cheap
- [x] Script steps an ECU-flashing app needs, if missing: a progress check (`range_value`), reading a value into the run's result, an optional step for a dialog that appears only sometimes; each test first on the fake app, documented with an example. If one is a large change, write it as a follow-up ticket instead and say so
- [x] Exploration's default deny list covers flash/program/download/write/erase-type commands (or the manual says how to add them before a Survey)
- [x] A worked example over HTTP from nothing to a published, background-run Script (Notepad++), in PowerShell, tested against the build (it runs as a black-box test)
- [x] Re-check: a fresh agent reading only the new manual repeats the plan of `manual-gaps.md`; no blocker left (its list appended to the Comments)
- [x] (found by ticket 11) Over the API, `ui_start` / a session's start starts an app before "explore this app first?" is answered, and with the user's own settings: a ticket 11 test started Notepad++ with the user's settings on the hidden desktop and its exit rewrote `%APPDATA%\Notepad++\config.xml`. Make the API ask exactly as the commands do (explore-first, `${own_settings}` / `new_instance` profiles), test first, and say it in the manual
- [x] Docs: the manual, `docs/api.md`, owning guides, file and test maps; coverage tests green

## Comments

**2026-12-16, implementer (branch `http-api-12`).**

Dropped first, closed by ticket 11: gaps 3 (where a run happens: `/api/background` and the single documented way), 4
(listing and closing apps on the hidden desktop, a hung one by `force`).

Decisions:
- Safety fix (box "found by ticket 11"): `POST /api/sessions/NAME/start` asks before anything starts
  (`relay.ask_before_start`): 409 `explore_first` (new question, answered by `explore`) for an app with no App Model and no
  answer; an app not running on the session's desktop starts with the profile's own settings (`new_instance` command with
  `${own_settings}`), and one whose profile has none is 409 `no_playground` (`confirm_real`). Answers are also taken at the
  top of the body (`new_instance`, `explore`, `confirm_real`). `background.start` (every background start: `ui_start`,
  runs, sessions) uses the profile's own-settings command line when there is one; two MCP background tests now expect it.
- Apps over HTTP: `GET /api/apps`, `GET /api/apps/APP` (with `profile` and `explore_first`), `GET|POST
  /api/apps/APP/profile`; JSON bodies and files with a byte order mark are accepted.
- Long runs: `GET /api/operations/ID/events?follow=0` returns `{state, events, next}` without blocking (the polling
  recipe in the manual); an operation's view has `last`. A `wait` outlasts an app that doesn't answer, up to its timeout
  (no upper limit), and cancel stops inside a wait.
- Script steps for an ECU-flashing app, all small, so no ticket 13: `range_value` / `range_at_least` checks, a `read`
  step into the run's `outputs` (done event, run record, result), `optional` steps (`skipped`), Parameter text typed
  literally (braces). Tests on a fake flashing app: `tests/unit/test_script_long_steps.py`.
- A chat turn's result names `script`, `script_error` and its last `text`.
- Exploration's deny list (`crawler.DENY`) has flash/program/download/upload/erase/write/burn/unlock/calibrate.
- Gap 26 (`until`): not built; the manual says to try the steps before the dangerous one in a session and run the whole
  Script only with the user's yes.
- The worked example "NOTEPAD++ OVER HTTP" in the manual runs as printed in Windows PowerShell 5.1 against the build:
  black-box group `example` (`tests/blackbox/test_example.py`, with a must-fail copy).

Gaps fixed in code: 1, 2 (id shown by the route; the rule in text), 5, 6, 7, 9, 10, 12, 14 (BOM), 20, 25 and the safety
box. In text: 8, 11, 13, 15-19, 21-24, 26, 27-37.

Re-check box left open: the orchestrator runs the fresh manual-only read (I spawn nothing) and appends its list here.

Checks (build of fe87cab): `py -3 -m pytest tests/unit -q` 1124 passed; `py -3 -m pytest tests/blackbox -q` (no LLM
group) 112 passed, 8 deselected, coverage green.

### Orchestrator, 2026-12-16: the re-check (second manual-only read)

28 gaps: 2 blockers, 13 slow-downs, 13 nits ([../manual-gaps-2.md](../manual-gaps-2.md)). Blockers: (1) a playground chat's agent may run a dangerous step (vFlash: a flash) with no Approval, since only non-playground Projects ask; (2) the manual doesn't say what a `click` does when the app's handler blocks (a flash run synchronously): a run reported failed while the flash goes on invites a second flash. Both, the slow-downs and the two examples that fail as written are fixed in a second round on branch `http-api-12b`; a third read checks again.

**2026-12-16, implementer, second round (branch `http-api-12b`).** The 28 gaps of
[../manual-gaps-2.md](../manual-gaps-2.md).

Decisions:
- Blocker 1: a dangerous action asks in every safety mode (`gate.Gate.dangerous`): a control or menu entry named with a
  device word (`crawler.DEVICE`, split out of `DENY`), the App Model profile's `deny` pattern, a Screen card's danger, a
  `ui_batch` / recipe step's `danger`. OK/Finish/Save stay free in the playground unless one of those marks them; a card
  that lists Finish now makes it ask there too (two tests that clicked a card-marked Finish in a Sandbox were moved to
  OK/Apply). `deny` therefore acts on chats too, not only on Explorations.
- Blocker 2: an action whose pattern call is still blocked after 1.5 s and whose app then answers no message is **sent,
  busy**: `ui_act` answers `ok: true, busy: true, note` (an `expect` is not checked: `verify.busy`); a Script step passes
  with `busy` (`PywinautoBackend.act` answers "busy"), kept in the run record; the next action is refused by
  `NotAnswering` before touching the app; the next step's reads wait within its timeout. A modal dialog (blocked call,
  app answering) is not busy. Measured on the demo app (`-BusyClick 15`, hidden desktop): busy after 6.2 s, one press
  per click (`tests/integration/test_busy_click.py`).
- Found on the way: `Session.check` (`ui_wait`, `ui_verify`, Python) ignored `range_value` / `range_at_least` and any
  unknown key, so a session's wait for a progress bar passed at once. It now takes the Script's check keys and fails an
  unknown one.
- Gap 7: no `step_start` event; the manual says the running step is the one after `last`. Gap 26: the worked example
  registers Notepad++ with `id = "npp"`. Gap 5: `Poll-Operation` (one call, its place in a file) in the worked example,
  and THE CONTRACT says how to keep the helpers in a file. Gap 21: the helper drops `System.Array`'s type data in 5.1.
  Gap 22: the GET IT block checks curl, the hashes of what it downloaded, and unpacks into a new folder first (run on a
  local fake release in both PowerShells).
- All other gaps are answered in the manual's text; nothing went to a new ticket.
- Checks (build of 4070eb1): `py -3 -m pytest tests/unit -q` 1136 passed; `py -3 -m pytest tests/blackbox -q` (no LLM
  group, the `example` group included) 112 passed, 8 deselected; `UIAGENT_BACKGROUND=1 py -3 -m pytest
  tests/integration/test_busy_click.py` passed. No LLM call. The re-check box stays open for the third manual-only read.

### Orchestrator, 2026-12-17: the third manual-only read

0 blockers ([../manual-gaps-3.md](../manual-gaps-3.md)): the plan works end to end from the manual alone. 6 places
where the agent would act unsafely and 2 examples that fail as written; fixed in a third round (`http-api-12c`).

**2026-12-17, implementer, third round (branch `http-api-12c`).** The 8 items of [../manual-gaps-3.md](../manual-gaps-3.md).

Decisions:
- Item 5 in code: `POST /api/background/close` asks 409 `in_use` (answered by `force`, nothing closed) while a running
  operation uses one of the apps (`Operation.pid` of a step-list run; a run with no known app, a chat turn or a job
  counts for every app), a session's call on it is in flight or got a 504 that no later call cleared (`relay.busy`), or
  the app does not answer (`background.hung`, `IsHungAppWindow`). The command `background close` has no engine to ask and
  is unchanged. The manual: check `GET /api/operations` and a read first, close by pid; the worked example does both.
- Item 6 in code: a run of a Script that is `running` is refused (400 with `operation`); `request_id` on `POST
  .../scripts/SCRIPT/run` makes a re-sent request answer the operation it started (while kept, 30 minutes) and start
  nothing. The operation view shows `pid` and `request_id`. The manual's "A run request whose answer was lost" says when
  to send again without one. Not added to `POST /api/runs` or Python runs (no device flow runs there today).
- Items 1-4 in text: single-instance apps never get `new_instance` (the `already_open` row, RULES 5, Sessions); no flash
  to learn a progress bar's scale; a 504 on an action is never re-sent, and waits are short repeated `call/ui_wait`.
- Items 2, 7, 8: `$answers` starts empty in step 2 with `Send-Answered`; `confirm` goes into the one request after the
  `danger` list is shown; step 4 answers `explore` and `new_instance` (safe: `-multiInst` profile); step 5 saves a new
  revision when the Script exists, so the example runs again. The chat example asks for the `path` Parameter and Save
  As, and checks the Parameter names from `form` before step 6.
- Black box: `test_example.py` now runs the example a second time in the same Box beside a stand-in "user" Notepad++
  (answered `already_open`, the stand-in untouched), and the chat example as printed with a fake `claude` that answers
  the example's Script (no LLM), then steps 6 to 8.

Checks (build of 2d600b1): `py -3 -m pytest tests/unit -q` 1142 passed; `py -3 -m pytest tests/blackbox -q` (no LLM
group, `example` included) 113 passed, 8 deselected. No LLM call.
