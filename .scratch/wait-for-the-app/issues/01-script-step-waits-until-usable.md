# 01: A Script step waits until its control or menu item can be used

**What to build:** A Script that clicks a button which is still disabled waits for it, instead of failing in under 0.1 s. A `menu` step waits the same way while its item is disabled or missing, or while the window has no menu yet. If time runs out, the step says the control was found but still disabled, and for how long.

Shared decisions: [spec](../spec.md), "For every wait" and P1.

**Blocked by:** 07 (it changes the same waits)

**Status:** ready-for-agent

- [ ] The fake Script app can react late on its fake clock: a dialog, a page or an enabled flag that changes some fake seconds after a press. The WinForms demo app gets an option that does the same (used by tickets 02, 03 and 05)
- [ ] Action steps wait until the target exists and is enabled, within the step's timeout. `wait`, `expect` and `read` are unchanged
- [ ] A `check` or `uncheck` whose box already has the wanted state still passes at once, also when the box is disabled
- [ ] `menu` steps wait while the item is disabled or missing, or the window has no menu
- [ ] On timeout the error says "still disabled" with the time waited, and doesn't suggest the keyboard or the mouse. A missing target or item keeps its own message
- [ ] The action is sent once; a busy app is still never pressed again; a cancel ends the wait
- [ ] An app that is ready at once is not slowed down
- [ ] Tests at the Script-run seam that fail on the baseline first, plus the probe's two Script cases for P1 on the demo app, on a hidden desktop
- [ ] Documentation updated: workflow and Practice guides, limitations, manual, file and test maps
