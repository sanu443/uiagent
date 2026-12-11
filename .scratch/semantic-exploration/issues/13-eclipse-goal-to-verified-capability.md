# 13: Eclipse end to end — "create Java project" becomes a verified Capability

**What to build:** the spec's real-app proof. On Eclipse, through the bridge backend and the real agent: Survey,
then the Goal "create Java project", ending with a verified Capability practised in a scratch-workspace Sandbox.

**Blocked by:** 05, 09, 10, 12

**Status:** ready-for-agent

- [ ] Eclipse profile declares a scratch-workspace Sandbox (start on a throwaway workspace, reset by recreating it)
- [ ] Integration test guarded by an environment variable: Survey + Goal ends with a `verified` "create Java project" Capability whose postcondition (project present in the tree) was checked
- [ ] Irrelevant branches (e.g. Languages preferences) appear as `pruned`, never clicked
- [ ] Nothing outside the scratch workspace changed; no OS file dialog browsed
- [ ] Run report recorded; `ASSUMPTIONS.md` updated with what held and what didn't
