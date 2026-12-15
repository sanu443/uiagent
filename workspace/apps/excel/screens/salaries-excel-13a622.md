# Screen: salaries - Excel

[← area Workbook](../areas/workbook.md) · State `XLMAIN:13a622c242` in [graph.json](../graph.json) · status `described`

Purpose: Main Excel window for the workbook 'salaries', with the Insert ribbon tab shown. A Document Recovery pane lists recovered files.

## How to reach it

Transitions: `salaries - Excel › path Insert`

## Fields

| Field | Meaning | Required (measured) | Accepted | Rejected (error) |
|---|---|---|---|---|
| Name Box | Shows or sets the selected cell or range. | no | `bad/name?`, `has space` | — |
| Formula Bar | Shows the contents of the selected cell. | not measured | — | — |
| Microsoft search | Searches Excel commands and help. | no | `Search`, `bad/name?`, `has space` | — |
| Zoom | Sets the zoom level of the sheet. | not measured | — | — |

## Constraints

- Undo and Redo were disabled when the crawler saw this window.
- Scroll Left and Scroll Right for the sheet tabs were disabled.
- To make a cell active, select it by its address: select dataitem#C2 (cells are dataitems whose AutomationId is the address; their value is the cell text). Don't type into the Name Box: the keystrokes land in the active cell and overwrite it.

## Dangerous controls

- Save writes the workbook to disk.
- Add Sheet creates a new worksheet.
- Insert ribbon commands (Table, PivotTable, charts, pictures, shapes, text box, and others) add objects to the workbook.
- Close closes the window.
