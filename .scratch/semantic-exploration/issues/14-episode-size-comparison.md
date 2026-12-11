# 14: Episode-size comparison on Eclipse

**What to build:** the measurement that picks the default Episode boundary. Run Describe on Eclipse with three
batchings (one dialog chain per call, several chains per call, a fixed number of actions per call) and compare
calls, tokens, time and Screen card quality from the run reports. Set the default from the result.

Stories: 35, 36.

**Blocked by:** 05, 06, 12

**Status:** ready-for-agent

- [ ] Episode batching is a run option with the three strategies
- [ ] Three runs on Eclipse produce comparable run reports (States described, calls, tokens, time)
- [ ] Results and the chosen default recorded in the ADR (or a new ADR) and `ASSUMPTIONS.md`; default changed in code if the measurement says so
