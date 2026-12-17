# 04: The agent learns which controls proved clickable

**What to build:** After a message click, the agent is told when nothing changed, so it tries another way. A control whose click did change something is marked `{clickable}` from then on, so it isn't discovered again each time.

Shared decisions: [spec](../spec.md), "What the caller gets" and "Remembering".

**Blocked by:** 01, and `wait-for-the-app` 03 (watching for a visible change)

**Status:** ready-for-agent

- [ ] The reply says "message click sent, nothing changed", with the time watched, when the tree didn't change
- [ ] When it did change, the GUI map records on that screen that the control is clickable by message
- [ ] Later snapshots and the map's control list show `{clickable}`, also in a new session on the same app
- [ ] The role stays `text`, and a marked snapshot line still works as a selector
- [ ] Plain captions, and controls whose click changed nothing, are not marked
- [ ] Failing to read or write the map never makes an action fail
- [ ] Surveys and the Frontier ignore the mark
- [ ] Tested at the `Session.act` seam on the demo app: the mark after a success, none on the caption
- [ ] Documentation updated: GUI map guide, README, manual, test map
