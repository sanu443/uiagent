# AGENTS.md — uiagent workspace

Where automation Scripts for desktop apps are made by an agent (Copilot CLI, Claude Code, …) and then run
by the user from **uiagent Studio** with one click. The uiagent code is the repo one folder up (`..`, its own
`AGENTS.md`); this folder holds only the apps, their Scripts and their documentation. Don't change uiagent's
architecture to fit one app: record the limit instead.

**To add a Script** ("add a script for Notepad that …"), follow
[`../.claude/skills/add-script/SKILL.md`](../.claude/skills/add-script/SKILL.md).

## File map

| Path | Owns |
|---|---|
| `apps/<id>/app.json` | One app: `{id, name, exe (path or URI such as ms-settings:), process, window (title regex)}` |
| `apps/<id>/scripts/<script-id>/script.json` | A step-list Script (uiagent's format: `uiagent/script.py` docstring, example in `uiagent/studio/store.py` `SCRIPT_EXAMPLE`) |
| `apps/<id>/scripts/<group>/<name>.py` (+ `.params.json`) | A Python Script (header line `# uiagent-script: {...}`), for Scripts that must read values back or need logic |
| `apps/<id>/` (rest) | The app's App Model: whatever Studio/Exploration writes (graph.json, knowledge.json, …) |
| `documentation/<id>/` | Everything known about the app: `notes.md` (what works, selectors, limits, verified dates) and any manuals the user drops here. Studio's one docs folder points here (Settings → Documentation folder) |
| `uiwork.py` | Helpers for Python Scripts: `open_app`, `windows` (Win32, works when UIA is broken), `Window` (tree, `find`, `one`, `read`, `act`; picks the pywinauto or bridge backend), re-exports `params`/`step`. Finds the uiagent code in `..` (override: `UIAGENT_REPO`) |
| `peek.py` | Print a window's UIA tree or `--find` controls, for exploring before writing a Script |
| `run.py` | Run one Script from the terminal exactly as Studio does: `py run.py <app> <script>`. For a run with a sanitized log and failure report (a PC whose data must stay there): `py -m uiagent test <app>/<script>` (`../docs/run-log.md`) |
| `register.py` | Register `apps/*/app.json` in Studio (App Model folder = `apps/<id>`) so the Scripts show in its sidebar |

## Apps

| App | Status |
|---|---|
| `windows-settings` | Blocked on this PC: Settings is a UWP app and its page content is not visible to UI Automation from here (see `documentation/windows-settings/notes.md`). `display/read_main_display.py` is written but unverified |
| `excel` | Working under input policy `no-input` (`documentation/excel/notes.md`). `table-and-sort` (step list, verified 2026-12-15): a blank workbook, a 6-row Name/Department/Salary table made an Excel Table, sorted by a column, saved as a file. Cells and the Save As file name are typed by posted keystrokes (`type`), not `set_value`. Playground: `%LOCALAPPDATA%\uiagent\sandbox\excel-playground` (scratch workbooks). App Model from Exploration + Practice (ticket 05): ribbon tabs, Create Table, Sort, Capability `sort-salary-largest-first`; `profile.json` explores the ribbon by `main_controls`. Agent-authored: `scripts/employee-table-create-sort-and-save/` (the same task, written, tested and published by a Studio Claude chat, 2026-12-15, ticket 07; `chats/` is the transcript). Rerun: `tests/integration/test_excel_authored.py` |
| `notepad-plus-plus` | Working under input policy `no-input`, also with `--background` (`documentation/notepad-plus-plus/notes.md`). `new-tab` (step list, verified 2026-12-15): types a text in a new tab, checks it, closes that tab unsaved. `profile.json`: the command line of a second instance, with a settings folder of uiagent's own (`${own_settings}`) |
| `notepad` | Working under input policy `no-input` (`documentation/notepad/notes.md`). Windows 11 Notepad (WinUI 3). `save-a-note` (step list, verified 2026-12-16): a new tab, the text, File > Save as, the full path typed, Save. Its WinUI menu bar opens by UIA Expand; a write right after a new tab is retried by the Runner. Playground: `%LOCALAPPDATA%\uiagent\sandbox\notepad-playground` |
| `eclipse` | Working under input policy `no-input` (`documentation/eclipse/notes.md`). Two agent-authored step lists, each written, tested and published by a Studio Script chat (2026-12-15, ticket 06): `set-up-a-small-java-project` (Copilot) and `set-up-a-small-java-project-2` (Claude) create project ScriptDemo with `src`, packages `app`/`app.util`, `app.Main` (prints the greeting), `app.util.Text`, `docs/README.txt`. Their `chats/` are the authoring transcripts. `forta-stiinta` (written by Claude Code, verified 2026-12-15): a Java project and a class whose main prints "Forta Stiinta". Project-scoped to a playground workspace; `profile.json` starts Eclipse with `-data <workspace>`. `new-project-wizard` (verified 2026-12-15 with `--background`): from a closed Eclipse, through its launcher, to the New Project wizard and Cancel; changes nothing. Rerun: `tests/integration/test_eclipse_authored.py`. Older verified workflows: the repo's `recipes/eclipse_*.json` and the Studio sample (`uiagent/studio/sample/eclipse/`) |

## Rules

- Run Python with `py` (the uiagent code needs pywinauto, installed for that interpreter).
- A Script is done only after it passed `py run.py …` twice from a fresh start, and everything the test created
  was cleaned up (see the skill).
- Keep each fact once: app facts in `documentation/<id>/notes.md`, file roles in the map above.
