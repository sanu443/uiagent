# Screen: Create Table

[← area Insert](../areas/insert.md) · State `NUIDialog:d7f2ebb3f4` in [graph.json](../graph.json) · status `described`

Purpose: Turns a cell range into an Excel table. It opens from Insert > Table.

## How to reach it

Transitions: `salaries - Excel › path Insert > Table`

## Fields

| Field | Meaning | Required (measured) | Accepted | Rejected (error) |
|---|---|---|---|---|
| Where is the data for your table? | The cell range that becomes the table. | no | `$A$1:$C$7`, `bad/name?`, `has space` | — |
| My table has headers | When checked, the first row of the range is used as column headers. | not measured | — | — |

## Dangerous controls

- OK converts the chosen range into a table, which changes the worksheet.
