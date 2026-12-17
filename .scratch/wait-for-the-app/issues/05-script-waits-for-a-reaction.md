# 05: A Script doesn't act on a screen that hasn't reacted

**What to build:** Between two actions, a Script waits until the app visibly reacted to the first one, instead of a fixed 0.25 s. If there is no reaction within 2 s it goes on, and the run marks that step. The probe's wizard case no longer writes page 2's value into page 1.

Shared decisions: [spec](../spec.md), P3, including its speed condition and fallback.

**Blocked by:** 01 (the fake app that reacts late), 03 (watching for a visible change)

**Status:** ready-for-agent

- [ ] Speed measured before the change: the Eclipse, Excel and Notepad workspace Scripts (median of 3 runs) and the existing measuring harness
- [ ] When the next step is another action, the runner goes on at the first visible change, or after the 2 s limit
- [ ] It doesn't wait when the step has its own `expect`, or when the next step is a `wait` or `expect`
- [ ] A step that saw no change passes, and its step event, the run record and the run log carry a mark saying so
- [ ] The steps inside a `ui_batch` follow the same rule
- [ ] Every action is sent once; a cancel ends the wait; saved Scripts run unchanged
- [ ] Speed measured after: no workspace Script takes more than 10 % longer. If that can't be met, keep today's pause, ship the authoring rule, write the measurement in the limitations, and say here which boxes were dropped
- [ ] The authoring rule is in the agent's prompt, the `add-script` skill and the manual: after an action that changes the screen, `wait` for something only the new screen has
- [ ] Tests at the Script-run seam that fail on the baseline first, plus the probe's wizard case on the demo app, on a hidden desktop. Tests that zeroed the old pause still test what they did
- [ ] Documentation updated: workflow, Practice and Studio guides, limitations with the rejected ideas from the spec, test map
- [ ] From the [speed addendum](../speed.md): a changed window list counts as a reaction without reading; the read made to see a reaction is the next step's read; the working hello Script takes at most 2.0 s (median of 5), measured with `measure_script.py`. Also blocked by 07
