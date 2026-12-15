# 02: Excel as a workspace app, with a hand-verified table-and-sort Script

**What to build:** Excel registered as a workspace app (app definition, notes, a playground folder for scratch workbooks) and a step-list Script, written and tested by hand (no Script chat yet), that does the spec's Excel task through UIA only: new blank workbook, write `Name` / `Department` / `Salary` with 6 rows, make it an Excel Table, sort by `Salary` descending, save to a given path. Parameters: file path, sort column, sort direction. The point is to learn which techniques Excel needs before an agent is asked to find them, and to close the general gaps found.

Known from the 2026-12-15 probe (the Excel notes): blank workbook, ribbon tabs, ribbon buttons and `set_value` on cells all work headless; typing needs `keyboard`; after `set_value` Excel stays in cell-edit mode and the Sort buttons stay disabled. The first-run "Need to import data?" popup must be dismissed if it shows. Still untried: Insert → Table and its dialog, the Sort dialog, Save As (Backstage + file dialog), closing without saving.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] Cell edit mode is solved by a general headless technique (for example, a window message to the grid that commits the entry), or the step uses `keyboard` policy and the limit is recorded. No Excel-only hack inside uiagent
- [x] The Script passes twice from a fresh start (Excel closed, scratch folder empty), run as Studio runs it
- [x] Oracle check through the UIA tree after each run: header cells and row order after sorting are as expected, and the saved file exists
- [x] Every step records which method it used (pattern, window message, keyboard); any step that needs keyboard or mouse is called out in the notes
- [x] Everything the runs created (workbooks, Excel instances) is removed
- [x] The Excel notes list selectors, workarounds and limits with the date verified; the workspace map and app table list Excel; limitations and ASSUMPTIONS are updated where a general fact changed
- [x] Studio's Sandbox check: confirm whether a chat on the Excel playground Project counts as `sandbox` (Excel's title shows the workbook, not the folder). If it never does, record it as a limit (or a general fix if one exists)

## Comments

Done 2026-12-15 (agent, Excel lane). Script: `workspace/apps/excel/scripts/table-and-sort/script.json` (status verified).
Backend: the native pywinauto client (`UIAGENT_BACKEND` unset). The spec says ".NET bridge"; Bitdefender deletes and
blocks `bridge.exe` on this PC, so nothing here built or ran it (ASSUMPTIONS A9 now says so).

- **Cell edit mode was a misdiagnosis.** `set_value` (ValuePattern) on a cell never reaches the workbook: the UIA value
  reads back, the status bar says Ready, but a typed formula stays text, Create Table offers `$A$1` only and the cells
  are blank after a redraw. The same "success that does nothing" happens on the Save As file name box (WM_SETTEXT:
  saved as Book1 anyway; it wrote `Documents\Book1.xlsx`, deleted) and on the Sort dialog's NetUI combobox items
  (SelectionItem: "All sort criteria must have a column specified").
- **General fix (not Excel-only): headless `type` / `keys` by posted window messages** (`uiagent/keymsg.py`): select the
  control through UIA, then `WM_CHAR` per character, Enter/Tab/`{F12}` as `WM_KEYDOWN`/`WM_KEYUP` with a 0.25 s pause
  after each key, to the control's own window or its nearest ancestor's (Excel: XLDESK forwards to the active cell).
  Used by `Session.act` under `headless` (keyboard policy unchanged), by both Backends and as two new Script steps
  `type` / `keys`. No chords (a posted message can't hold Ctrl). Unit tests: `tests/unit/test_keymsg.py`.
- Sort is done with the ribbon (select the column's header cell, Data → Sort Z to A / A to Z); the Sort dialog is not
  usable headless (posted letters also fire the dialog's mnemonics). Save As: F12 posted to the selected header cell
  opens the classic dialog; F12 posted to the main window right after the ribbon click was lost once.
- Method per step: Invoke (Blank workbook, Table, OK, Sort, Save), SelectionItem (tabs, header cell), Toggle (headers),
  ValuePattern (only to clear the file name), posted messages (`type` table + file name, `keys` F12). No keyboard or
  mouse policy step. Recorded in `workspace/documentation/excel/notes.md`.
- Runs: twice through `UIAGENT_EXCEL=1 py -m pytest tests/integration/test_excel.py` (fresh Excel each, oracle =
  header cells, rows sorted by Salary descending with matching names, file exists) and twice as Studio Test runs
  (`POST .../scripts/table-and-sort/run {test, switch: here}`, Studio started Excel; oracle after each). ~70-90 s a run.
  First Studio cold start failed: attaching to the just-started Excel raised a COM error instead of AppNotRunning;
  fixed generally in `studio/runs.py start_or_attach` (any attach error while starting = not up yet; unit test in
  `test_studio_runs.py`).
- **Sandbox check: never `sandbox` on Excel.** Studio's `shows`/`detect` match the playground folder in window titles;
  Excel shows "Book1 - Excel" / "<file> - Excel". So a chat on the playground stays in `ask` mode and a Test run gets
  409 "may have another Project open" until `switch: here`. Recorded as a limit (limitations.md, Safety); no general
  fix found (a folder named "Excel" would make every Excel window count as the Sandbox).
- Cleanup: every Excel instance started for the runs was closed through its window (or by pid for probe instances);
  workbooks deleted; the playground folder is empty. The previous session's Excel (pid 12740) was killed by pid.
- Docs: `workspace/documentation/excel/notes.md`, `workspace/AGENTS.md` (apps table), `AGENTS.md` (file map, test
  map), `docs/limitations.md`, `ASSUMPTIONS.md` A2/A9, `README.md` (ui_act, input policy), `docs/studio.md` (steps,
  start-or-attach), `uiagent/mcp_server.py` (INSTRUCTIONS, ui_act), Studio's agent prompt (`store.system_prompt`).
- Unit suite: 300 passed.
- Commit: e951136.
