# 02: Excel as a workspace app, with a hand-verified table-and-sort Script

**What to build:** Excel registered as a workspace app (app definition, notes, a playground folder for scratch workbooks) and a step-list Script, written and tested by hand (no Script chat yet), that does the spec's Excel task through UIA only: new blank workbook, write `Name` / `Department` / `Salary` with 6 rows, make it an Excel Table, sort by `Salary` descending, save to a given path. Parameters: file path, sort column, sort direction. The point is to learn which techniques Excel needs before an agent is asked to find them, and to close the general gaps found.

Known from the 2026-12-15 probe (the Excel notes): blank workbook, ribbon tabs, ribbon buttons and `set_value` on cells all work headless; typing needs `keyboard`; after `set_value` Excel stays in cell-edit mode and the Sort buttons stay disabled. The first-run "Need to import data?" popup must be dismissed if it shows. Still untried: Insert → Table and its dialog, the Sort dialog, Save As (Backstage + file dialog), closing without saving.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Cell edit mode is solved by a general headless technique (for example, a window message to the grid that commits the entry), or the step uses `keyboard` policy and the limit is recorded. No Excel-only hack inside uiagent
- [ ] The Script passes twice from a fresh start (Excel closed, scratch folder empty), run as Studio runs it
- [ ] Oracle check through the UIA tree after each run: header cells and row order after sorting are as expected, and the saved file exists
- [ ] Every step records which method it used (pattern, window message, keyboard); any step that needs keyboard or mouse is called out in the notes
- [ ] Everything the runs created (workbooks, Excel instances) is removed
- [ ] The Excel notes list selectors, workarounds and limits with the date verified; the workspace map and app table list Excel; limitations and ASSUMPTIONS are updated where a general fact changed
- [ ] Studio's Sandbox check: confirm whether a chat on the Excel playground Project counts as `sandbox` (Excel's title shows the workbook, not the folder). If it never does, record it as a limit (or a general fix if one exists)
