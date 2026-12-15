# 07: Projects, Exploration and App Model from the terminal

**What to build:** Every GUI action still missing: import and manage Projects, plan, start, follow and cancel Explorations, run web research, and read, export and import the App Model.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 02 (The engine starts itself, plus the parity test)

**Status:** done (2026-12-16)

- [x] Projects can be imported, listed, shown, changed, marked as playground, explored and forgotten
- [x] An Exploration first prints its plan and estimate; it runs only after a second command or an explicit yes flag
- [x] Progress can be followed, and a running job cancelled, from another command
- [x] App Model summary and pages can be read; export and import print what was added, upgraded and kept
- [x] A Survey of Notepad++ runs in the background without taking the focus
- [x] Once tickets 05 and 06 are also done, the parity test's missing list is empty; only the permanent exceptions remain

## Comments

### 2026-12-15, implementation

Groups `project`, `explore`, `model` (`uiagent/commands/`); usage in `AGENT_MANUAL.md`, design in `docs/studio.md` (The engine
and the commands; Exploration jobs). `tests/unit/parity_missing/07-*.txt` is gone.

Decisions later tickets rely on:

- `explore plan` only estimates (exit 0); `explore start APP JOB` or `plan --yes` runs it. Jobs of every kind (Project
  reading, research, plans the agent made in a chat) are listed, followed and cancelled with `explore`.
- `commands/explore.py`: `follow(ctx, app, job)`, `ended(job)` (exit 1 unless done) and `say_started` serve any command
  that starts a job.
- An engine on the hidden desktop starts the app there (`studio/jobs.py`, `default_backend`, through `B.start`) and then
  calls `B.track()`: ticket 04, which starts such an engine, may move that call to the engine's start. `save` then also
  records a provider CLI that happens to run at that moment.
- App open on the user's desktop: `start` exits 2 before anything runs; the flag is `--new-instance`. There is no
  `--use-open` here: an engine can't move to the other desktop. `POST .../jobs/<jid>/start` answers 409 `already_open`.
- New, not in the page: `explore plan APP --mode research` (web research of an app that is already registered).

Fixed on the way:

- Bundled sample: the 404 "state" came from **importing** its export (any save or Survey of it failed the same way);
  its export alone worked here. Its `graph.json` lacked fields; the file is completed, and older copies are when loaded.
- Cancelling a research job did not stop its Survey, and it ended as "done".
- A menu item known from before but gone or disabled now ended the whole Survey with an error.

Checked:

- Unit tests with fakes for every command, and `tests/integration/test_explore_background.py` (`UIAGENT_BACKGROUND=1`) from the exe and
  source: an engine on a hidden desktop starts Notepad++ there and surveys it, the foreground window is never its, the
  cursor is not moved, a second Survey is cancelled from another command, the App Model is exported with the app version.
  `%APPDATA%\Notepad++` was the same afterwards.

Not verified:

- That Survey used a separate Notepad++ with its own settings folder (`-settingsDir`, in the App Model's `profile.json`),
  not the user's session, on purpose: a Survey types into dialog fields, and Notepad++ Preferences apply at once. Tickets
  08 and 09 should do the same (`workspace/documentation/notepad-plus-plus/notes.md`).
- The test starts the engine on the hidden desktop through `B.run`; a user command for that comes with ticket 04.
- A real general Exploration (LLM) and a real web search through these commands; both ran with fakes.
- The last criterion: for the coordinator, after 05 and 06 are merged.

- Parity (coordinator, after merging 05, 06 and 07): `parity_missing/` is gone and `test_parity.py` passes. Only `/api/pick` and
  `/api/apps/{}/reveal` are left as exceptions.
