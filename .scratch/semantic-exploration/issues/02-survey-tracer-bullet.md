# 02: Survey tracer bullet — menus to a structural graph and a routing-only app index

**What to build:** the thinnest end-to-end Exploration. Calling the Exploration entry point for an app, with an
injected UIA backend and **no agent**, reads the menu tree, opens each menu dialog read-only, dismisses it with
Cancel, and writes an App Model folder for that app: the structural graph (States, Transitions) and a short app
index that only routes. A second run on the same app finds the existing App Model and continues from it instead
of starting over. The run ends with a report (States found, actions, time).

This ticket also introduces the test seam every later ticket uses: a fake backend that serves trees built with the
existing `fakes` helper and applies scripted Transitions (menu item X opens dialog Y, Cancel closes it), and a temp
folder the test reads the App Model from.

Stories: 2, 5, 10, 12, 26 (graph + index layers), 27, 31, 35 (counts/time), 37, 38, 39, 40.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Exploration entry point takes an app, a backend, an optional agent (none here), a budget and an App Model location; runs with no LLM configured
- [ ] App Model lives per app outside the code (configurable folder, like the GUI map's), contains no pixel positions
- [ ] A State is identified by window class + a control fingerprint that ignores numeric AutomationIds: the same fake dialog served with new numeric ids gives the same State
- [ ] Structural graph is written only by the crawler; every State and Transition carries Knowledge status `seen`
- [ ] App index is routing-only: a test asserts it holds no screen details (no control lists, no selectors)
- [ ] Second run on an existing App Model loads it and skips known Transitions
- [ ] Budget (actions, depth, time) ends the run predictably; a test hits each limit
- [ ] Run report returned and saved: States found, Transitions, actions, elapsed time
- [ ] Existing GUI map tools and their tests unchanged and green
- [ ] File map in `AGENTS.md` and a new App Model guide under `docs/` (linked from `AGENTS.md`) describe the module, the App Model layout and the test seam
