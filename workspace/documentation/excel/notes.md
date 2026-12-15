# Excel: what works through uiagent

Microsoft 365 Excel (`C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE`), UIA only (never COM, per the
agent-authored-scripts spec). There is no `apps/excel/` folder yet: no app.json and no Scripts.

## Verified 2026-12-15 (native client, `headless` policy, a separate instance started with `EXCEL.EXE /x`)

| What | Selector / action | Result |
|---|---|---|
| Start screen | window "Excel", `list "Templates" >> listitem "Blank workbook"` | `click` → method `invoke`, opens "Book1 - Excel" |
| First-run teaching popup on the Data tab | `window "Need to import data?" >> button "Got it"` | `click` → `invoke`. Appears the first time the Data tab opens; a Script must dismiss it if present |
| Ribbon tabs | `tabitem#TabHome`, `#TabInsert`, `#TabData`, … | `select` works; the tab's groups and buttons then appear under `pane "Lower Ribbon"` |
| Sort buttons | `button#SortAscendingExcel`, `#SortDescendingExcel`, `#SortDialog` ("Sort...") | Found. Disabled while a cell is in edit mode (below) |
| Cells | `dataitem#A1` (class `XLSpreadsheetCell`); the value is the cell's text | Found by AutomationId; `dataitem[name^="A1"]` matches A1, A10, A11 …, so use `#A1` |
| Write a cell | `set_value dataitem#A1 "Name"` | method `value`; read back as the cell's value |
| Type into a cell | `type dataitem#A2 …` | Refused under `headless`: needs `keyboard` policy |
| Cell context menu | `context_menu dataitem#B2 "Insert..."` (Script step or `ui_act`) | Headless: the grid ignores `WM_CONTEXTMENU`; the Apps key posted to the grid (`EXCEL7`, the thread's focus window) opens the menu in the UIA tree; Invoke on the item opened the Insert dialog. About 12 s (slow snapshots) |
| Name Box | `combobox "Name Box" >> edit "Name Box"` | Found on the start screen; not found again after the probe's actions (not investigated) |

## Open problems

- **Cell edit mode.** After `set_value` the status bar reads "Cell Mode Enter" and the ribbon's Sort buttons are
  disabled; `select`/`click` (Invoke) on another cell did not commit the entry. A headless commit (a window message
  to the grid, or a UIA pattern) is still to be found; otherwise the step needs `keyboard` (Enter).
- Not tried yet: Insert → Table (Format as Table) and its dialog, the Sort dialog, Save As (Backstage view and the
  file dialog), closing without saving, and reading many rows (the grid realizes only visible cells: limitations.md).
- Studio decides whether a chat is in its Sandbox from window titles. Excel's title shows the workbook name, not a
  folder, so a playground folder of workbooks may never count as "shown" (untested).
