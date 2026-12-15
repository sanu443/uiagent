# Screen: salaries - Excel

[← area Data](../areas/data.md) · State `XLMAIN:2c8dc9fe4b` in [graph.json](../graph.json) · status `described`

Purpose: Main Excel window for the workbook 'salaries' with the Data ribbon tab selected. It shows commands for getting, sorting, filtering and outlining data, plus the sheet grid. A Document Recovery pane is also open.

## How to reach it

Transitions: `salaries - Excel › path Data`

## Fields

| Field | Meaning | Required (measured) | Accepted | Rejected (error) |
|---|---|---|---|---|
| Name Box | Shows the address or name of the selected cell or range. Type a reference here to go to it. | no | `bad/name?`, `has space` | — |
| Formula Bar | Shows the content of the selected cell. The crawler saw no actions on it. | not measured | — | — |
| Microsoft search | Search box for finding Excel commands and help. | no | `Search`, `bad/name?`, `has space` | — |
| Zoom | Slider that sets the zoom level of the sheet. | not measured | — | — |

## Constraints

- Undo and Redo are disabled, so no edits have been made yet.
- Properties and Workbook Links are disabled.
- Clear and Reapply (filter) are disabled.
- Show Detail and Hide Detail are disabled.
- The Document Recovery pane lists recovered files that may need to be saved.
- To make a cell active, select it by its address: select dataitem#C2 (cells are dataitems whose AutomationId is the address; their value is the cell text). Don't type into the Name Box: the keystrokes land in the active cell and overwrite it.
- The two sort buttons on the Data tab change name with the active cell: 'Sort A to Z' / 'Sort Z to A' for text, 'Sort Smallest to Largest' / 'Sort Largest to Smallest' for numbers. Target them by AutomationId: button#SortAscendingExcel, button#SortDescendingExcel.

## Dangerous controls

- Sort A to Z and Sort Z to A reorder the data on the sheet.
- Sort... opens the Sort dialog, which reorders data.
- Remove Duplicates deletes rows.
- Text to Columns splits cell contents into other cells.
- Flash Fill fills cells with values.
- Subtotal, Consolidate, Group... and Ungroup... change the sheet's data or structure.
- Data Validation... changes the rules for which values cells accept.
- Filter hides rows.
- Refresh All reloads data from connections.
- Get Data, From Text/CSV, From Web and From Table/Range import data into the workbook.
- Add Sheet creates a new worksheet.
- Save writes the workbook to disk.
