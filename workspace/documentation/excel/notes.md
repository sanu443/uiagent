# Excel: what works through uiagent

Microsoft 365 Excel (`C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE`), UIA and window messages only
(never COM, per the agent-authored-scripts spec). App: `apps/excel/app.json` (window `Excel$`, process
`EXCEL.EXE`). Playground (Sandbox) for scratch workbooks: `%LOCALAPPDATA%\uiagent\sandbox\excel-playground`,
registered in Studio as the Project "Scratch workbooks" (playground).

## Scripts

| Script | What | Verified |
|---|---|---|
| `table-and-sort` (step list) | Blank workbook → type Name/Department/Salary + 6 rows from A1 → Insert → Table (Create Table, headers) → select the sort column's header cell → Data → Sort Z to A / A to Z → F12 → type the path → Save. Parameters: `path` (the .xlsx), `sort_column` (Name/Department/Salary), `direction` (Descending/Ascending) | 2026-12-15: twice from a fresh start through `tests/integration/test_excel.py` and twice as a Studio Test run (Studio started Excel), each followed by the oracle (header cells, rows in descending Salary order, file on disk). About 70-90 s a run |
| `employee-table-create-sort-and-save` (step list, agent-authored) | The same task, written and handed over by a Studio Script chat (Claude provider) without seeing `table-and-sort`. Published revision 2 | 2026-12-15: two Studio Test runs (70.9 s, 71.1 s; Salary descending, then Department ascending), each followed by the oracle. Report: `.scratch/agent-authored-scripts/runs/excel-07.md` |

Every step runs without input (no focus change, no physical input). Methods: Invoke (Blank workbook, ribbon buttons, OK,
Save), SelectionItem (ribbon tabs, the header cell), Toggle (My table has headers), ValuePattern only to clear the
file name box, `WM_CHAR`/`WM_KEYDOWN` posted to a window (`type`, `keys`) for the cells, F12 and the file name.

## App Model (Exploration, 2026-12-15)

`apps/excel/` holds an App Model built by a Studio Exploration job (Goal: make the data an Excel table and sort it)
and Practice. Profile `apps/excel/profile.json`: `main_controls` (Insert, Insert > Table, Data, Data > Sort...,
Home: Excel has no native menu), a deny list for the File tab, Share, Comments and the window buttons, Save As /
Open / "Microsoft Excel" as system windows, and a Sandbox that restarts Excel as `excel.exe /x /p <ws>
<ws>\salaries.xlsx` on a fresh copy of `%LOCALAPPDATA%\uiagent\sandbox\excel-template` (a plain Name/Department/
Salary sheet), ready when `#A1` shows. States: the workbook window, the Insert and Data tab pages, Create Table,
Sort, Sort Options. Verified Capability: `sort-salary-largest-first`. Screen cards carry the constraints below
(Sort dialog lists, Name Box, sort button names), which Practice needed to succeed (uiagent limitations.md E3).

## Verified 2026-12-15 (native client, input policy `no-input`)

| What | Selector / action | Result |
|---|---|---|
| Start screen | window "Excel", `listitem "Blank workbook"` | `click` → Invoke, opens "Book1 - Excel" |
| Ribbon tabs | `tabitem#TabHome`, `#TabInsert`, `#TabData`, … | `select` works; a tab's buttons then appear (under `pane "Lower Ribbon"`) |
| Cells | `dataitem#A1` (class `XLSpreadsheetCell`, value = the cell's text). Inside an Excel Table the header row becomes `headeritem#A1` | Use `#A1` (any role); `dataitem[name^="A1"]` matches A1, A10, … |
| **Write cells** | `type dataitem#A1 "Name\tDepartment\tSalary\nAna\tSales\t4200\n…"` | Selects A1 through UIA, posts the characters to the nearest window up the tree (XLDESK; XLMAIN works too), Tab/Enter as `WM_KEYDOWN` with 0.25 s pauses: Excel moves right on Tab and back to column A on Enter (AutoReturn). 6 rows × 3 columns in about 8 s. The values are real (a typed `=F2+F3` computes) |
| `set_value` on a cell | `set_value dataitem#A1 "Name"` | **Looks done, isn't**: the UIA value reads back "Name", status bar "Ready", but the workbook never gets it (a formula stays text, Create Table sees an empty sheet, the cells are blank after a redraw). Never use it for cells |
| Insert → Table | `button#TableInsertExcel` → `window "Create Table"`: `edit "Where is the data for your table?"` (shows `$A$1:$C$7` when the data is real), `checkbox "My table has headers"`, `button "OK"` | Without input. `set_value` on the range edit (NetUIRefedit) is ignored too: let Excel detect the range and `expect` it |
| Sort | Select the column's header cell (`headeritem[value="Salary"]`), then `button#SortDescendingExcel` ("Sort Z to A") / `#SortAscendingExcel` on the Data tab | Sorts the whole Table by that column. Without input |
| Sort dialog | `button#SortDialog` → `window "Sort"`: `combobox "Sort by"` / `"Order"` (NetUIDropdown, own hwnd) | **Not usable without input**: selecting a list item through UIA shows it but OK answers "All sort criteria must have a column specified"; posted Down arrows work, but typed letters fire the dialog's mnemonics ("a" pressed Add Level). The ribbon buttons above do the job |
| Save As | `keys <header cell or window> "f12"` → `window "Save As"` (`#32770`): `edit#1001` "File name:", `button "Save"` | F12 posted as a message opens the classic dialog (no Backstage). `set_value` on the file name box changes the text but the dialog saves as "Book1" anyway; clear it with `set_value ""`, then `type` the full path, `expect` its value, Save. An existing file asks `window "Confirm Save As"` (Yes/No) |
| Close | `close` on the main window (WM_CLOSE) | A saved workbook closes with no prompt; an unsaved one asks (`button "Don't Save"`) |
| First-run popup on the Data tab | `window "Need to import data?" >> button "Got it"` | Appears once per Windows user; not seen in the 2026-12-15 runs (dismissed earlier). A Script has no "if present" step, so a fresh user profile would show it over the ribbon |
| Cell context menu | `context_menu dataitem#B2 "Insert..."` | Without input: the Apps key posted to the grid opens the menu in the UIA tree (ticket 03). About 12 s |
| Name Box | `combobox "Name Box" >> edit "Name Box"` (aid 1001, like the Save As file name box) | **Don't `type` into it**: it has no window of its own, so the keystrokes go to the grid and overwrite the active cell. To move to a cell, `select dataitem#C2` |
| Sort buttons' names | `button#SortAscendingExcel` / `#SortDescendingExcel` | Named "Sort A to Z" / "Sort Z to A" when the active cell holds text, "Sort Smallest to Largest" / "Sort Largest to Smallest" when it holds a number: target the AutomationId |

## Limits and gotchas

- Each step takes 2-4 s: every snapshot of Excel's window (about 1300 nodes) is slow.
- The F12 posted right after clicking Sort on the ribbon was lost once (focus still in the ribbon); posting it to
  the header cell (which is selected first) works every time.
- Studio decides "is the playground open" from window titles; Excel's title shows the workbook name, never the
  folder. So a chat on the Excel playground is always in `ask` mode, and a Studio Test run is answered "may have
  another Project open" until the Author says it is open (`switch: here`). Uiagent limitations.md, Safety.
- A just-started Excel failed its first UIA call with a COM error ("An event was unable to invoke any of the
  subscribers"); Studio now keeps waiting while the app comes up.
- Reading many rows: the grid realizes only the visible cells (limitations.md).
