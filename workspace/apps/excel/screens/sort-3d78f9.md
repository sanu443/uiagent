# Screen: Sort

[← area Data](../areas/data.md) · State `NUIDialog:3d78f9e913` in [graph.json](../graph.json) · status `described`

Purpose: Sort dialog. Defines one or more sort levels and applies them to the selected data.

## How to reach it

Transitions: `salaries - Excel › path Data > Sort...`

## Fields

| Field | Meaning | Required (measured) | Accepted | Rejected (error) |
|---|---|---|---|---|
| Sort by | The column to sort by for this level. | no | `bad/name?`, `has space` | — |
| Sort On | What to sort on for this level. | no | `Cell Values`, `bad/name?`, `has space` | — |
| Order | The sort order for this level. | no | `A to Z`, `bad/name?`, `has space` | — |
| My data has headers | When checked, the first row is treated as headers and is not sorted. | not measured | — | — |

## Constraints

- Move Up and Move Down are disabled when only one level exists.
- Options... opens the Sort Options dialog.
- Its Sort by and Order lists can't be set without a real keyboard: set_value or select shows the item, but OK then answers 'All sort criteria must have a column specified'. To sort by one column, don't use this dialog: select a cell of that column, then press Sort A to Z or Sort Z to A on the Data tab.

## Dangerous controls

- OK sorts the data and reorders rows on the sheet.
- Delete Level removes a sort level from the dialog.
