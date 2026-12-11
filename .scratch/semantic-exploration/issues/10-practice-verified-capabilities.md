# 10: Practice — Capabilities verified in a Sandbox

**What to build:** for a Goal the agent proposes a Capability (params, preconditions, steps, postcondition). The
deterministic runner resets the app's declared Sandbox, runs the Capability in Practice mode (OK/Finish allowed only
here), and checks the postcondition in the tree. Only a pass saves it as `verified` with `verified_on` (app version,
date). A failure goes back to the agent with the failure's change report for a fix, up to a retry limit. Without a
declared Sandbox, Practice refuses to run.

Stories: 22, 23, 24, 25.

**Blocked by:** 06

**Status:** ready-for-agent

- [ ] Sandbox declared in the app's profile (how to start on a throwaway location, how to reset); Practice refuses without one
- [ ] Capability format is machine-readable (params, preconditions, steps, postcondition, verified_on, status) so the runner and later Flows can use it
- [ ] Fake app: stub proposes a Capability whose postcondition holds → saved `verified` after a Sandbox reset
- [ ] Stub proposes a broken Capability, then a fixed one after receiving the change report → verified on retry; the Fix call received the change report
- [ ] Retry limit reached → Capability saved as not verified, with the last failure
- [ ] Capability linked by name from its area guide and the Screen cards it touches (not copied)
- [ ] Run report adds Capabilities verified
- [ ] App Model guide documents the Capability format, Practice mode and Sandbox profile
