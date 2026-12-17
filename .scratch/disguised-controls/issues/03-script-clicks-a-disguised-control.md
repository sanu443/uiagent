# 03: A Script can click a disguised control

**What to build:** An ordinary `click` step works on a disguised control, so a Script can start from vFlash's start page. A click that changed nothing fails the step, so a run never passes by doing nothing.

Shared decisions: [spec](../spec.md), "What the caller gets". Uses the watch for a visible change from [wait-for-the-app](../../wait-for-the-app/spec.md). That feature's ticket 05 changes the runner's pause too: whichever is second reuses the first one's wait.

**Blocked by:** 01, and `wait-for-the-app` 03 (watching for a visible change)

**Status:** resolved

- [x] A `click` step falls back to the message click on both Backends. The bridge posts it from the Python side
- [x] The step fails if nothing changes within its timeout, and says the click was sent and nothing changed
- [x] The step's own `expect` decides instead when it has one. So does a `wait` or `expect` step right after it (the spec names only the step's own `expect`; agreed while making the tickets)
- [x] This failure applies to message clicks only. Any other step that saw no change is treated as `wait-for-the-app` says
- [x] The method is in the run log
- [x] Surveys and Exploration never send a message click
- [x] Scripts that click proper buttons behave as before
- [x] Tests at the Script-run seam: changed, nothing changed, `expect` overrides, a following `wait` decides
- [x] A black-box check on the built exe: a Script clicks the demo form's Label in a Background run
- [x] Documentation updated: Practice guide, manual, limitations, test map

## Comments

2026-12-17, implementer (branch `wait-for-the-app-dc-03`):

- **Built**: a Script's `click` calls the Backend's new optional `click(node, shown)`, which tries the patterns, then posts the
  message click, and answers the method. `act` stays without it, so Surveys, the Probe and Practice can't send one
  (`Runner.messages` is set by `script.run` only). `Runner._must_react` waits for a change with `_reacted`, up to the step's own
  timeout, when no check follows; without one the step fails ("the click was sent to its window (message:click) and nothing changed
  within N s"). The step event, the run log and the run record carry `method` for every click.
- **The bridge** answers a new command, `rect` (where an element is now), and is DPI aware, so that the check of the element against its
  window is the native client's. It now also tries toggle, select and expand for a click, as the native client does.
- **Found on the way, fixed for `ui_act` too**: a minimized window is shown for the click, and controls that come back with it
  looked like the app's reaction. A caption was marked `{clickable}` that way (ticket 04). The tree to compare with is now
  read after the window was shown and before the click is sent.
- **Decision**: Scripts don't write to the GUI map. They have no Session or map, and the agent that wrote the Script has marked the
  control already when it tried the click with `ui_act`.
- **Evidence**: `tests/unit/test_script_message_click.py` (22 of its 29 failed before the change; the rest guard what stays),
  `tests/integration/test_disguised_click.py` on its own hidden desktop: a Script through the native client and the bridge, from a
  minimized window, "Open ..." passes and the caption fails. Black box, an exe built in this worktree:
  `test_a_script_clicks_a_text_that_only_the_app_knows_is_clickable` passed.
- **Limits** (docs/limitations.md): any change counts, a clock too; an effect in a window that the step didn't search needs a check.
- **Not this ticket's**: `test_notepad_pp_new_tab_then_text` (black box) fails on an exe of 073e684 as well. The Witness doesn't see
  the new tab while it is still empty: the Script has typed the text by its next look.
- **Not tested**: vFlash, the visible desktop.
