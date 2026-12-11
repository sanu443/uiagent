# 02: Validate Exploration end to end on Eclipse

**What to build:** run the implemented Exploration (seed, Survey, Triage, Describe, Practice) on a real Eclipse through the bridge Backend and the real Agent, fix what breaks, and record the run. Everything else in this spec stands on it.

**Blocked by:** None (can start immediately).

**Status:** done

- [x] A Goal-driven Exploration produces described Screen cards and at least one verified Capability (create a Java project)
- [x] Failures found are fixed or recorded in ASSUMPTIONS.md / docs/limitations.md
- [x] Run report saved under .scratch/semantic-exploration/runs/

**Result (2026-12-11):** three seed + Survey + Triage + Describe + probe + Practice runs on Eclipse with the CLI agent; `create-java-project` verified on the first attempt each time, 12 Screen cards. Fixed: areas reused from the seed, area names differing in case, probe skipped after an action-budget stop. Open: docs/limitations.md E1, E2. Report: `.scratch/semantic-exploration/runs/2026-12-11-ticket02-eclipse-end-to-end.json`.
