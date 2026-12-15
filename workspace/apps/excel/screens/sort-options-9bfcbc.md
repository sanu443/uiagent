# Screen: Sort Options

[← area Data](../areas/data.md) · State `bosa_sdm_XL9:9bfcbcb8b5` in [graph.json](../graph.json) · status `described`

Purpose: Sort Options dialog. Sets case sensitivity and sort direction for the Sort dialog.

## How to reach it

Transitions: `salaries - Excel › path Data > Sort...` → `Sort › invoke button "Options..."`

## Fields

| Field | Meaning | Required (measured) | Accepted | Rejected (error) |
|---|---|---|---|---|
| Case sensitive | When checked, the sort treats uppercase and lowercase letters as different. | not measured | — | — |
| Sort top to bottom | Sorts rows. | not measured | — | — |
| Sort left to right | Sorts columns. | not measured | — | — |

## Constraints

- You can choose only one of Sort top to bottom and Sort left to right.
