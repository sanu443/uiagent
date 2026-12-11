# 05: .NET bridge backend and a real Survey of Eclipse

**What to build:** Exploration runs against real apps on this PC despite A9 (the native UIA client returns empty
trees). The prototype's .NET bridge becomes a real backend behind the same backend interface as the pywinauto one,
and the Survey of Eclipse runs end to end through it, writing an App Model with real States and Transitions.

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] Bridge backend implements the backend interface from ticket 02; selectable per run; pywinauto backend still the default where it works
- [ ] Bridge is built without new Python packages (repo rule: pywinauto only); build step documented
- [ ] Integration test, guarded by an environment variable like `test_eclipse.py`: Survey of Eclipse ends with New Java Project, New Class and Preferences recorded as States and no denied item fired
- [ ] Run report numbers for that run recorded in the App Model guide or ASSUMPTIONS.md (compare with pass 1: 60 actions / 136 s / 41 States)
- [ ] A9 entry in `ASSUMPTIONS.md` and `docs/limitations.md` updated to say how Exploration works around it; file map updated
