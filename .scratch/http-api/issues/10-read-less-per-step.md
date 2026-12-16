# 10: Read less per step

**What to build:** Make each step cheaper on big apps: read the window or subtree a selector starts from instead of the whole app, let a caller skip the read after an action, and measure waiting on UIA change events. Measure before and after.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** none (code in session.py/snapshot.py/script runner; rebase on 03 if it touches the same reads)

**Status:** ready-for-agent

- [ ] Baseline measured and recorded in `docs/limitations.md`: one `ui_act` (click + changes), one Script step with `expect`, one wait, on Notepad++, Eclipse and the big WinForms window (5,000 elements; see "Speed and turns" there), on a hidden desktop
- [ ] Scoped reads: resolving a selector reads only the window (or subtree) it starts from when that is unambiguous; results identical to a full read (unit tests on fake trees, including refs and `diff`); falls back to the full read when scope is unknown
- [ ] After an action, a caller can ask for no change report (`changes: false` or similar in `ui_act`/the session route), saving the second read; default behaviour unchanged
- [ ] Waits (`expect`, resolving a missing target) re-read only the scope they wait on
- [ ] UIA change events (StructureChanged, property changes) tried as a wake-up for waits and the tree watch, behind a switch, with polling as the fallback; kept only if measured reliable on the three apps, else written up as rejected with the evidence
- [ ] (from ticket 03) Actions and tool calls also check `_uia.check_answering` before reading, so a hung app fails fast there too
- [ ] (from ticket 03) Measure whether `IUIAutomation2.AutoSetFocus = false` keeps pattern calls from moving the focus (the `no-input` promise); turn it off if it does and nothing breaks
- [ ] After numbers recorded beside the baseline; no test weakened; `ASSUMPTIONS.md` A4 updated
- [ ] Documented: `docs/limitations.md`, `docs/workflow.md`, tool descriptions / `INSTRUCTIONS` / README / manual for any new option
