# 03: A Script can click a disguised control

**What to build:** An ordinary `click` step works on a disguised control, so a Script can start from vFlash's start page. A click that changed nothing fails the step, so a run never passes by doing nothing.

Shared decisions: [spec](../spec.md), "What the caller gets". Uses the watch for a visible change from [wait-for-the-app](../../wait-for-the-app/spec.md). That feature's ticket 05 changes the runner's pause too: whichever is second reuses the first one's wait.

**Blocked by:** 01, and `wait-for-the-app` 03 (watching for a visible change)

**Status:** ready-for-agent

- [ ] A `click` step falls back to the message click on both Backends. The bridge posts it from the Python side
- [ ] The step fails if nothing changes within its timeout, and says the click was sent and nothing changed
- [ ] The step's own `expect` decides instead when it has one. So does a `wait` or `expect` step right after it (the spec names only the step's own `expect`; agreed while making the tickets)
- [ ] This failure applies to message clicks only. Any other step that saw no change is treated as `wait-for-the-app` says
- [ ] The method is in the run log
- [ ] Surveys and Exploration never send a message click
- [ ] Scripts that click proper buttons behave as before
- [ ] Tests at the Script-run seam: changed, nothing changed, `expect` overrides, a following `wait` decides
- [ ] A black-box check on the built exe: a Script clicks the demo form's Label in a Background run
- [ ] Documentation updated: Practice guide, manual, limitations, test map
