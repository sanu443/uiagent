# 03: `ui_act` reports a change when it comes

**What to build:** After an action, `ui_act` watches the app and answers as soon as something changed. A dialog that opens after 1.5 s is listed and learned. If nothing changes it says so after 2 s, with the time it watched.

Shared decisions: [spec](../spec.md), P2. This ticket owns the "watch for a visible change" that ticket 05 and the [disguised-controls](../../disguised-controls/spec.md) tickets 03 and 04 reuse. Same function as ticket 02 and `disguised-controls` 01: don't build them at the same time.

**Blocked by:** 01 (the demo app that reacts late)

**Status:** ready-for-agent

- [ ] With a change report, the reply comes at the first visible change, or after the limit (2 s by default) with wording that gives the time watched
- [ ] A dialog that opens late is in `opened`, and the GUI map learns it
- [ ] With `expect`, the check decides how long to wait and the report describes the app after it. There is no second wait
- [ ] `changes: false` and a busy app answer as today; an unreadable tree right after an action is still waited out
- [ ] In `ui_batch`, only the combined report at the end waits for a change. The steps in between stay as they are until ticket 05
- [ ] The action is sent once, and an app that reacts at once is not slowed down
- [ ] The model's instructions and the tool description say: when nothing changed, check or wait before repeating the action
- [ ] New assumption A19, "An app's reaction to an action shows in its tree within 2 s", with the status and evidence from the spec (A18 belongs to `disguised-controls`)
- [ ] Tests at the `Session.act` seam that fail on the baseline first, plus the probe's "dialog opens late" case on the demo app, on a hidden desktop. Tests that zeroed the old pause still test what they did
- [ ] Documentation updated: README tool table, manual, workflow guide, limitations (the first change may not be the last one; give an `expect` for a certain result)
