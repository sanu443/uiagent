# 09: The release: build, release tests on the API, the suite gates publishing

**What to build:** Replaces exe-blackbox-tests 11. The release script tests the exact build it stages; the work PC's release tests use the API; nothing is published.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04, 07, 08

**Status:** ready-for-human (merged into http-api; boxes 5 acceptance run and 6 publishing wait for the user; the gate is closed by 2 Survey tests, fixed in the review)

- [x] `release-tests/run-tests.ps1` drives Studio functions through the API (`Invoke-RestMethod`, PowerShell 5.1 and 7) and target apps through the API or MCP; still no Python needed; its unit tests pass
- [x] `publish-release.ps1` runs the black-box suite on the build it staged and stages nothing for publishing when a test fails or a required app is skipped; says whether the LLM group ran on this build
- [x] The staged files copied to a clean folder pass the release tests
- [x] The release guide says which tests to run when, with measured times; the manual and `docs/prompts/copilot-test.md` tell the work PC's agent to download, check checksums and run the tests
- [ ] The acceptance test (`acceptance-test.ps1`, its prompt) uses the API-first manual; one run on the last build for Notepad++ and Eclipse, result in the comments
- [ ] Publishing waits for the user's OK (not done in this ticket)

## Comments

Built on `http-api-09` (merged with the `http-api` tip 9761b42, ticket 08 done).

- **Release tests through the API** (`release-tests/run-tests.ps1`): an engine per tested app (`engine start --background --json`
  from the copy, `GET /api/engine` api 1; stopped before the app's processes are swept, so it never outlives its app), the app
  registered by `POST /api/apps` with the workspace folder as App Model folder, sessions + `call/ui_act|ui_wait`, the six reads
  through `/api/read/*`, the `call` test watched by `POST /api/read/tree/watch`, Studio's Script saved, published and run as an
  Operator (`.../run`, `published`, `new_instance`), the must-fail Script and Eclipse's project as files through `POST /api/runs`.
  Decisions: `Invoke-WebRequest`, not `Invoke-RestMethod` (5.1 reads JSON only up to 2 MB; an Eclipse tree is bigger; the
  script's own `Parse-Json` reads it), no proxy for 127.0.0.1; the Script witness stays a `tree --watch` process (it must wait for
  an app that is not started yet; the watch route needs it running), MCP stays one test per editor. Unit test with a fake engine
  (C# `TcpListener` in the fake exe): engine started, app registered with `X-Studio: 1`, engine stopped, no leftovers.
- **The gate** (`release-gate.ps1`, unit-tested on made-up reports): both reports name this build's `--version`; no suite failure;
  no skip outside the LLM group; release tests PASSED with Notepad++ and Eclipse tested (`-RequiredApps`; Notepad not required,
  since the user often has it open). The suite got `--report FILE` (conftest; checked in `test_suite.py`): outcomes, reasons,
  `llm.mode` real|fake|not run and the tries' real calls. `publish-release.ps1` stages `uiagent-tests.zip` too, copies
  `.release\` to `dist\release-check\<time>\`, checks SHA256SUMS, unpacks with Windows' tar, runs the release tests (PS 5.1) and the
  suite (`--llm-fake` by default, `-Llm` for real), and removes `.release\` when the gate is closed. `-SkipGate` only with `-StageOnly`.
- **Seen** (`publish-release.ps1 -StageOnly -SkipTests` on 2072660, after a run at dde7b0d whose unit step passed 1082): release
  tests on the staged files from the clean folder **PASSED 20/20** (Notepad++, Notepad, Eclipse; 4.6 min); suite **103 passed,
  2 failed** in 23 min, LLM group on fakes 3 passed; **GATE: CLOSED**, `.release\` removed. Also seen: `-Break` fails (PS 7), all
  apps pass in PS 5.1 from the repo.
- **The two failures are not this ticket's**: `test_exploration.py::test_a_survey_of_notepad_plus_plus_and_its_app_model` and
  `test_users_app.py::test_a_survey_leaves_the_users_notepad_plus_plus_alone` fail every time (rerun: 2 failed, 4 passed): the
  Survey stops with `NotAnswering: notepad++.exe ... handled no message within 2 s` (ticket 10's hung-app check, `_uia.check_answering`)
  right after attaching to a fresh Notepad++. `uiagent/` is identical to ticket 08's build (d1c28f6); no run of these groups after
  ticket 10 was recorded. Needs a fix (likely a longer first wait, or not checking during the Survey's menu loop) before a gate opens.
- **Acceptance test** (box open: real LLM calls, user's OK needed): `acceptance-test.ps1` and its prompt now work API-first
  (PowerShell allowed, the manual's helper kept in `api.ps1`, engine.json in the agent's data folder; one read also by command,
  MCP task kept). Not run. Estimate per run: 1 agent session (`claude -p` sonnet, 30-60 min, ~150-300 model calls inside) + Studio
  chat turns for task 3, ~2-6 per app (4-12 `claude -p` messages).
- Publishing: not done (waits for the user). Real LLM calls in this ticket: 0.
