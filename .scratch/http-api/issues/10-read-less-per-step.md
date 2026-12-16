# 10: Read less per step

**What to build:** Make each step cheaper on big apps: read the window or subtree a selector starts from instead of the whole app, let a caller skip the read after an action, and measure waiting on UIA change events. Measure before and after.

Shared decisions: [spec](../spec.md), section "Amendment: architecture review".

**Blocked by:** none (code in session.py/snapshot.py/script runner; rebase on 03 if it touches the same reads)

**Status:** done (merged into http-api)

- [x] Baseline measured and recorded in `docs/limitations.md`: one `ui_act` (click + changes), one Script step with `expect`, one wait, on Notepad++, Eclipse and the big WinForms window (5,000 elements; see "Speed and turns" there), on a hidden desktop
- [x] Scoped reads: resolving a selector reads only the window (or subtree) it starts from when that is unambiguous; results identical to a full read (unit tests on fake trees, including refs and `diff`); falls back to the full read when scope is unknown
- [x] After an action, a caller can ask for no change report (`changes: false` or similar in `ui_act`/the session route), saving the second read; default behaviour unchanged
- [x] Waits (`expect`, resolving a missing target) re-read only the scope they wait on
- [x] UIA change events (StructureChanged, property changes) tried as a wake-up for waits and the tree watch, behind a switch, with polling as the fallback; kept only if measured reliable on the three apps, else written up as rejected with the evidence
- [x] (from ticket 03) Actions and tool calls also check `_uia.check_answering` before reading, so a hung app fails fast there too
- [x] (from ticket 03) Measure whether `IUIAutomation2.AutoSetFocus = false` keeps pattern calls from moving the focus (the `no-input` promise); turn it off if it does and nothing breaks
- [x] After numbers recorded beside the baseline; no test weakened; `ASSUMPTIONS.md` A4 updated
- [x] Documented: `docs/limitations.md`, `docs/workflow.md`, tool descriptions / `INSTRUCTIONS` / README / manual for any new option

## Comments

2026-12-16, implementer (branch `http-api-10`):

- **Harness**: `tests/integration/measure_reads.py` (own hidden desktop `uiagent-measure`, own Notepad++ settings and
  Eclipse workspace/configuration, apps ended by pid). `tests/fixtures/demo_app.ps1 -Items N` makes the big WinForms
  window. Before/after table in `docs/limitations.md` ("Speed and turns").
- **Decision, Session vs Script runner.** A whole read is what gives refs out (`RefRegistry`), and every Session reply
  shows refs. So in the Session only refs are read alone (`Session._ref_alone`: a control with a runtime id that was
  unique in the last whole read, still answering with it in this process, not in a minimized window); selectors in
  `ui_act`/`ui_wait`/`ui_verify` keep whole reads. The Script runner has no refs, so its steps read only the windows
  their selector names (`uiagent/scope.py`).
- **Decision, how a window scope stays exact.** Matching window titles through Win32 is not UIA's tree (SWT reports a
  product name, owned dialogs are nested in their owner, Notepad++'s About box is a pane). A UIA condition search for
  every Window element is exact but walks the whole app: 1.8 s of a 5.7 s read at 5,000 elements, 0.5 of 0.7 s on
  Eclipse, 0.12 of 0.21 s on Notepad++. So the scope is used only from 1,000 elements (`SCOPE_FROM`) and when the
  named windows held less than half of the last whole read; one match or none is trusted, several read whole.
- **`changes: false`** on `ui_act` (MCP argument, `call ui_act --no-changes`, `Session.act(changes=False)`): no
  change report and no `opened`. The engine's session route (ticket 02/03) passes tool arguments through, so it gets it
  with no change. `ui_batch` keeps its report.
- **UIA events rejected** with the evidence in limitations.md: WinForms raised them, Notepad++ and Eclipse none on the
  hidden desktop. Not tried on the user's desktop (RULES: hidden desktop only).
- Changed in the read path only: `snapshot.refresh`, `snapshot.window_elements` (new), `Session.act` / `_locate` /
  `_ref_alone` / `_refs_alone` / `expect`, `Runner.look` / `report` / `find` / `wait` / `run_step` /
  `_rewrite_if_lost`, `script._await`, `PywinautoBackend.snapshot` / `snapshot_scope`.
- After merging ticket 03: `snapshot.check_answering` (wraps `_uia.check_answering`) is called by `Session.act` before
  anything, by `Session.snap` and `_ref_alone`, and by `PywinautoBackend.snapshot` / `snapshot_scope`; a Script step
  waits it out like an unreadable moment, then fails in words. `_uia._with_timeouts` sets `AutoSetFocus` off
  (`UIAGENT_UIA_AUTO_SET_FOCUS=1` back on): pattern calls 0.3 s instead of 1.8-2.3 s on all three apps, Eclipse's focus
  moved 2 of 3 times instead of 3 of 3 (the rest is SWT itself); the demo and Notepad++ had no focus on the hidden
  desktop. Baseline and after were both re-taken on the merged code (`http-api` 7a2353a vs this branch).
