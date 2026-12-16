# 12: The manual is enough on its own

**What to build:** Close the gaps found when an agent planned a Notepad++ and a vFlash flow from `AGENT_MANUAL.md` alone ([../manual-gaps.md](../manual-gaps.md): 9 blockers, 19 slow-downs, 9 nits). Where a gap is a missing route or field, build it (test first); where it is missing text, write it.

Shared decisions: [spec](../spec.md). Goal from the user (2026-12-16): an agent with only the manual can drive the headless application to automate flows in GUIs such as vFlash or Notepad++.

**Blocked by:** 11 (background routes, the tests off the CLI, manual edits)

**Status:** ready-for-agent

- [ ] Every blocker fixed: app registration over HTTP with its id and `model_dir` (and the app's profile writable or documented), a `background` choice for runs/jobs through the API (or a documented single way), following a long run from a shell that times out (operation state shows the current step; a polling recipe; PS 5.1 timeouts), Script steps for a long busy action (largest step timeout, a busy app during `wait`, cancel during a wait), the danger question consistent across routes, the chat flow's result over HTTP (Script id, `ended`)
- [ ] Every slow-down fixed or answered in the manual; nits where cheap
- [ ] Script steps an ECU-flashing app needs, if missing: a progress check (`range_value`), reading a value into the run's result, an optional step for a dialog that appears only sometimes; each test first on the fake app, documented with an example. If one is a large change, write it as a follow-up ticket instead and say so
- [ ] Exploration's default deny list covers flash/program/download/write/erase-type commands (or the manual says how to add them before a Survey)
- [ ] A worked example over HTTP from nothing to a published, background-run Script (Notepad++), in PowerShell, tested against the build (it runs as a black-box test)
- [ ] Re-check: a fresh agent reading only the new manual repeats the plan of `manual-gaps.md`; no blocker left (its list appended to the Comments)
- [ ] (found by ticket 11) Over the API, `ui_start` / a session's start starts an app before "explore this app first?" is answered, and with the user's own settings: a ticket 11 test started Notepad++ with the user's settings on the hidden desktop and its exit rewrote `%APPDATA%\Notepad++\config.xml`. Make the API ask exactly as the commands do (explore-first, `${own_settings}` / `new_instance` profiles), test first, and say it in the manual
- [ ] Docs: the manual, `docs/api.md`, owning guides, file and test maps; coverage tests green
