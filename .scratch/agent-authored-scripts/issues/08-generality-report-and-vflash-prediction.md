# 08: Generality report and the vFlash prediction

**What to build:** Close direction 1 of the roadmap. A table of every step technique used (UIA pattern, native Win32 menu, context menu, keyboard policy, editor text, grid cell, ribbon, file dialog) against Eclipse and Excel: worked or not, and why. From it, a prediction of what will work on vFlash, which no agent can test.

**Blocked by:** 06 (Eclipse), 07 (Excel)

**Status:** ready-for-agent

- [ ] The table and the vFlash prediction are in limitations.md (general limits) and the feature's runs folder (evidence)
- [ ] ASSUMPTIONS entries that changed are updated with dates
- [ ] The roadmap marks direction 1 done (or says what is left) and points to the report
- [ ] A fresh agent can route from the root instructions to the report

## Comments

2026-12-15: not started (07's integration test is still open). Inputs gathered so far are in
[../progress-2026-12-15.md](../progress-2026-12-15.md):

- Methods per step: [runs/eclipse-06.md](../runs/eclipse-06.md), [runs/excel-07.md](../runs/excel-07.md), and the
  Excel notes.
- How UFO² treats Excel: a COM API for Office, generic UIA for every other app.
- The Copilot-vs-Claude evidence.
- The Bitdefender finding for ASSUMPTIONS A9.
