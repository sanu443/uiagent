# 05: Excel App Model through Exploration

**What to build:** An App Model for Excel built by uiagent's own Exploration, so a Script chat on Excel starts from known screens rather than from nothing. An Exploration profile for Excel (what is safe to press, extra entries, the playground Sandbox) and a Studio Exploration job (plan, estimate, OK, progress) on a Goal around the spec's task: ribbon tabs Home / Insert / Data, the Create Table and Sort dialogs, Save As. The Survey decides what is safe by English names, and the ribbon is not a Win32 menu, so the job tests whether Exploration works off Eclipse at all.

**Blocked by:** 02 (Excel app, its Sandbox, and the techniques it needs)

**Status:** done

- [x] An Exploration job runs on Excel from Studio and finishes inside its budget, leaving Excel and the scratch folder as they were
- [x] The App Model has Screen cards for the Insert and Data ribbon tabs and the Create Table / Sort dialogs, and at least one Capability verified by Practice (for example "sort the selected table")
- [x] Whatever Exploration can't do on a ribbon app (Frontier, State keys, safety by name, dialog dismissal) is recorded as a limit, or fixed if the fix is general
- [x] The App Model guides and the Excel notes are updated

## Comments

Done 2026-12-15 on the native pywinauto client (`UIAGENT_BACKEND` unset; the spec says "bridge", but Bitdefender
blocks `bridge.exe` on this PC, so it was not built or run). No COM, no physical input. Own Studio on port 8772
(`UIAGENT_STUDIO_DIR=%LOCALAPPDATA%\uiagent\studio-excel`).

- **Exploration job** from Studio (plan → estimate → OK → progress), App Model folder `workspace/apps/excel`, Goal
  "make the data an Excel table and sort it by a column": done inside its budget, 6 States (workbook window, Insert
  tab page, Data tab page, Create Table, Sort with 16 controls, Sort Options), 10 actions, 481 s, 2 Describe calls,
  77k tokens, 3 Triage calls, 0 errors, 4 forms probed. Screen cards for the Insert and Data tabs and the Create
  Table / Sort dialogs (`workspace/apps/excel/screens/`). A first run found three crawler gaps, fixed in general
  form (TDD, `tests/unit/test_explore_survey.py`): an app with no native menu had an empty Frontier (new profile
  key `main_controls`, Frontier kind `control`, `Crawler.fire_path`); a ribbon tab page reached by a path became no
  State (now its own State); Office dialog bodies live in a child `NetUIHWND` window that `own_controls` skipped
  (now only nested top-level windows are skipped). The Sandbox needed a ready signal other than a menu bar
  (`sandbox.ready` selector, `tests/unit/test_explore_practice.py`).
- **Practice** (claude CLI agent, the profile's WorkspaceSandbox): `sort-salary-largest-first` **verified** on the
  first attempt, 18k tokens, 33 s (select `dataitem#C2`, Data tab, `button#SortDescendingExcel`, postcondition
  `dataitem#C2[value="7300"]`). Four earlier Practice runs (3 attempts each, ~32k tokens each) failed: the agent
  used the Sort dialog (its lists can't be set headless), typed into the Name Box (the keys land in the active
  cell), and guessed the sort buttons' names (they change with the cell type). Fix: Practice's context now carries
  each Screen card's constraints and its prompt lists `type`/`keys` and says to follow the constraints (TDD:
  `test_the_agent_writing_a_capability_sees_what_screen_cards_say_does_not_work`); the three facts were written on
  the cards with `knowledge.note_screen`. The Goal names the expected top row (Dan, 7300) because the App Model has
  no cell contents; without it the agent guessed the postcondition's value. The failed attempt's described
  Capability and the unverified Goals were removed.
- **Limits recorded**: docs/limitations.md E3 (ribbon Exploration needs the profile; tab pages share the title;
  Save As only by F12/Backstage and a system dialog; Document Recovery pane after a force-kill ends up on a card;
  Practice needs card constraints), M8 still applies (safety by English names: the profile denies File tab,
  Share, Comments, window buttons).
- **Docs**: docs/app-model/survey.md (Frontier `control`), real-apps.md (`main_controls`, what Excel taught the
  crawler), practice.md (`ready`, constraints in the context), workspace/documentation/excel/notes.md (App Model,
  Name Box, sort button names).
- **Left as found**: the sandbox Excel instances were stopped by pid, `%LOCALAPPDATA%\uiagent\sandbox\excel-ws`
  removed; the template (`excel-template\salaries.xlsx`) stays for the Sandbox. Unit suite: 305 passed.
