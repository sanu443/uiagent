# 13: Eclipse end to end — "create Java project" becomes a verified Capability

**What to build:** the spec's real-app proof. On Eclipse, through the bridge backend and the real agent: Survey,
then the Goal "create Java project", ending with a verified Capability practised in a scratch-workspace Sandbox.

**Blocked by:** 05, 09, 10, 12

**Status:** done

- [x] Eclipse profile declares a scratch-workspace Sandbox (start on a throwaway workspace, reset by recreating it)
- [x] Integration test guarded by an environment variable: Survey + Goal ends with a `verified` "create Java project" Capability whose postcondition (project present in the tree) was checked
- [x] Irrelevant branches (e.g. Languages preferences) appear as `pruned`, never clicked
- [x] Nothing outside the scratch workspace changed; no OS file dialog browsed
- [x] Run report recorded; `ASSUMPTIONS.md` updated with what held and what didn't
