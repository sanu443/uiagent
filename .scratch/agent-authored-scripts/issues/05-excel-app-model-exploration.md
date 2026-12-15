# 05: Excel App Model through Exploration

**What to build:** An App Model for Excel built by uiagent's own Exploration, so a Script chat on Excel starts from known screens rather than from nothing. An Exploration profile for Excel (what is safe to press, extra entries, the playground Sandbox) and a Studio Exploration job (plan, estimate, OK, progress) on a Goal around the spec's task: ribbon tabs Home / Insert / Data, the Create Table and Sort dialogs, Save As. The Survey decides what is safe by English names, and the ribbon is not a Win32 menu, so the job tests whether Exploration works off Eclipse at all.

**Blocked by:** 02 (Excel app, its Sandbox, and the techniques it needs)

**Status:** ready-for-agent

- [ ] An Exploration job runs on Excel from Studio and finishes inside its budget, leaving Excel and the scratch folder as they were
- [ ] The App Model has Screen cards for the Insert and Data ribbon tabs and the Create Table / Sort dialogs, and at least one Capability verified by Practice (for example "sort the selected table")
- [ ] Whatever Exploration can't do on a ribbon app (Frontier, State keys, safety by name, dialog dismissal) is recorded as a limit, or fixed if the fix is general
- [ ] The App Model guides and the Excel notes are updated
