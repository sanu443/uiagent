# 07: A Script step reads only what it needs and wakes when the app changes

**What to build:** The overhead that isn't the app's goes: the menu walk, whole reads where one window is named, reads repeated with nothing done in between, and sleeping on after the window is already there.

Shared decisions: [speed addendum](../speed.md), decisions 1 to 5.

**Blocked by:** None (can start immediately). Ticket 06 works on selectors and typing at the same time.

**Status:** ready-for-agent

- [ ] `tests/integration/measure_script.py`: the working hello Script on its own Notepad++ on a hidden desktop, per step the time spent in reads, menu, actions and sleeps. Baseline written below first
- [ ] The main window is found without listing its menu (Backends that can't tell keep today's way)
- [ ] Decision 3: one window read by its handle; the 1000-element limit no longer keeps small apps on whole reads
- [ ] Decision 2: every wait of the runner and of Script checks wakes on a changed window list; cancel still ends it
- [ ] Decision 4: a tree is used again only when no action was sent since
- [ ] Answers stay the ones of a whole read: the tests of scoped reads and the runner keep passing, or a changed one says why
- [ ] The working Script takes at most 2.9 s (the pause after an action still there), Eclipse and Excel are not slower
- [ ] ADR 0006 in `docs/adr/`: ask the cheapest source that can tell, with the measurements and the rejected ideas
- [ ] Documentation updated: "Speed and turns" in the limitations, workflow guide, Practice guide, file and test maps
