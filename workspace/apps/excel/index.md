# App Model: Microsoft Excel

Purpose: not known yet (seed from docs, or Describe)

Read only the area your task needs. Statuses: unknown → seen → described → verified; `unverified` = from docs, never observed; `pruned` = skipped for a Goal.

## Areas

| Area | Open when the task is … | Status |
|---|---|---|
| [Insert](areas/insert.md) | — | described |
| [Data](areas/data.md) | — | described |
| [Workbook](areas/workbook.md) | — | described |

## Goals

- sort the data by Salary (column C), largest first; Dan's 7300 should then be the first row `verified`

## Layers

- Structural graph: [graph.json](graph.json), 6 States, 10 Transitions, 0 open Frontier items. Crawler-written only.
- Capabilities: 1 (1 verified), listed in their area guide.
- Run reports: runs/.
