# 07: Exploration and the App Model

**What to build:** Tests that explore an app without an LLM and read the App Model that results.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [x] With no App Model, starting work gives exit 2 and names both flags; `--no-explore` goes on without a question, and the answer is remembered
- [x] An Exploration prints its plan first and runs only after the yes
- [x] A short Survey of Notepad++ ends with an App Model whose summary and pages name a dialog that the witness saw
- [x] The Survey changed no setting and no open document
- [x] A running Exploration can be followed and cancelled from another command
- [x] Export from one data folder and import into a clean one gives the same pages and says what was added
- [x] Without an LLM provider, the commands that need one say what is missing and exit 1

## Comments

**Built** (2026-12-16): `tests/blackbox/test_exploration.py`, group `exploration` (4 tests, about 7 min, nearly all of it the Survey).
No change to the shared fixtures (`box.py`, `conftest.py`); the test uses `Box.env(**more)` for the clean data folder.

Decisions (no user available):
- One long test holds the Survey and everything that needs its App Model (plan, witness, unchanged settings and document,
  follow/cancel, export/import): a Survey costs ~4 min, and tests must not depend on each other.
- "Starting work" is checked at `chat new`, `author new` and `call ui_start` (all exit 2, naming both flags, nothing started);
  `--no-explore` at `chat new` is then remembered (`explore first` says so, `chat new` without a flag goes on).
- "A dialog that the witness saw": Notepad++'s dialogs are `window` elements inside its main window in the tree. The test
  takes every such name the witness saw and requires a `screens/` page naming it, and the name in `model show` and in
  `index.md` or an area page.
- "Changed no setting": Notepad++'s `config.xml` is compared per setting with its state after a plain start and close in the
  same settings folder. Not counted as settings: a dialog's remembered position (`...Position`) and an empty Find-history entry,
  both written because the Survey opened the Find dialog (seen in a run; a changed option such as `matchCase` still fails it).
  "No open document": the witness's last tree has one tab `new 1`, titled `new 1 - Notepad++` (no `*`).
- "Without an LLM provider": the Box hides both. `provider status` says `not installed` for each; `chat say` (Copilot and
  Claude) and `author say` exit 1 naming the missing CLI and how to get it; `explore plan` (general) is exit 0, a Survey-only
  plan that says describing needs an LLM (as the manual says). `call ui_learn` is left out: it needs an attached app and the
  answer yes, and its message comes from `UIAGENT_AGENT`, not a provider.
- The group's test that must fail: `test_the_app_model_check_can_say_no`.
- Seen on the committed build (4117b1c): `4 passed in 394.51s`. All boxes ticked; the last one covers `chat say` and `author say` (see above for `explore plan` and `call ui_learn`).

Found:
- **A Survey through an engine that a command started by itself runs on the user's desktop and attaches to the user's own
  copy of the app** (`studio/jobs.py` `default_backend` → `runs.start_or_attach`); without a playground Project it starts the
  app plainly with the user's settings, ignoring `profile.json`. The first run of this test very likely did that: a plain
  `notepad++.exe` (pid 20936, started 13:13:27, title `*new 4 - Notepad++`) appeared on the user's desktop and was left open
  (not ended: it may hold the user's session). The test now starts `engine start --background` and imports a playground
  Project; AGENT_MANUAL.md (EXPLORATION AND THE APP MODEL, "What it may do") and docs/blackbox-tests.md say so. A code fix
  (refuse or warn when a job would attach to an app on the user's desktop) is left for a later ticket.
- AGENT_MANUAL.md said `model export` onto an existing file is exit 1; it is exit 2 naming `--overwrite`. Manual fixed.
- `chat new APP --playground` without a playground Project says "add one in Studio, or POST .../projects": it should name
  `project import APP PATH --playground` (the HTTP API is internal). Not changed here.
