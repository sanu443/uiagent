# 04: The agent learns which controls proved clickable

**What to build:** After a message click, the agent is told when nothing changed, so it tries another way. A control whose click did change something is marked `{clickable}` from then on, so it isn't discovered again each time.

Shared decisions: [spec](../spec.md), "What the caller gets" and "Remembering".

**Blocked by:** 01, and `wait-for-the-app` 03 (watching for a visible change)

**Status:** resolved

- [x] The reply says "message click sent, nothing changed", with the time watched, when the tree didn't change
- [x] When it did change, the GUI map records on that screen that the control is clickable by message
- [x] Later snapshots and the map's control list show `{clickable}`, also in a new session on the same app
- [x] The role stays `text`, and a marked snapshot line still works as a selector
- [x] Plain captions, and controls whose click changed nothing, are not marked
- [x] Failing to read or write the map never makes an action fail
- [x] Surveys and the Frontier ignore the mark
- [x] Tested at the `Session.act` seam on the demo app: the mark after a success, none on the caption
- [x] Documentation updated: GUI map guide, README, manual, test map

## Comments

2026-12-17, implementer (branch `wait-for-the-app-wfa-03`):

- **Built**: a message click after which the watch saw a change is written to the GUI map (`screens[NAME].clickable`, next to
  `controls`, which is replaced on every look). `Session.snap` marks the matching elements (`Node.clickable`), and `Node.marks`
  shows it with the states. `Node.states()` stays the app's own, so the mark is never reported as a change.
- **Selectors**: a line copied with its `{...}` didn't parse at all before, for any state (`button "Go" {disabled}`), though the
  instructions promise it does. The parser now ignores a block of states after an element.
- **Decisions**: with `changes: false` nobody looked, so nothing is marked. A selector that finds several controls now marks none. A
  moved focus doesn't count as a change. A map file with valid JSON of the wrong shape is now rebuilt like a broken one.
- **Evidence**: `tests/unit/test_remember_clickable.py` (9 of its first 14 failed before the change; the rest guard what stays),
  `tests/integration/test_disguised_click.py` 14 of 14 on its own hidden desktop, with the mark in a second session and none on
  the caption.
- **Limits** (docs/limitations.md): whatever else changes at that moment marks the control too; nothing takes a mark away; it is
  kept per window title. A line copied with `value=` or `label=` is still no selector (older, not touched).
- **Not tested**: vFlash, the visible desktop.
