# 04: A restart waits until the old app has closed

**What to build:** When Studio restarts an app on another Project on the user's desktop, it starts the app only after the old one has ended. If the app is still open after 20 s, perhaps because it asks about unsaved work, nothing is started and the user is told.

Shared decisions: [spec](../spec.md), P4. The restart on the hidden desktop already waits; its behavior doesn't change.

**Blocked by:** None (can start immediately)

**Status:** resolved

- [x] The restart waits until the app's processes have ended, up to 20 s, and starts the app as soon as they have
- [x] If they haven't ended, nothing is started, and the answer says the app is still open and may be asking something
- [x] The app is never ended by force
- [x] Tested where Studio's Project tests already replace the process calls: closes at once, closes late, never closes. The last two fail on the baseline first
- [x] Documentation updated: Studio guide, limitations, and the manual if the answer is visible through the API

## Comments

2026-12-17: built in `uiagent/studio/projects.py` (`_close`, `_running_here`), with `ask_to_close` taken out of
`background.close` and used by both, and `background.same_session`.

- Processes are looked at every 50 ms (a look takes about 10 ms), up to 20 s. Still open: RuntimeError, so the run is recorded
  as failed and the API answers 400 "... is still open 20 s after it was asked to close, and may be asking something".
- Tests in `tests/unit/test_studio_projects.py` on faked process calls and a fake clock: closes at once (starts at 0 s), after
  12 s (starts within 0.2 s of it), never (nothing started, through the HTTP route). All three failed on the baseline: it
  started the app at 3 s, in the last two while the old one was open.
- Real run: a renamed copy of Notepad++ on the hidden desktop `wfa-04`, through the branch for the user's desktop. Three
  restarts took 0.24, 0.13 and 0.13 s; with unsaved text its Save question stayed open and after 20.06 s nothing was started.
- `taskkill /IM` is gone. On that desktop it said SUCCESS and closed none of Notepad++, the WinForms demo and Character Map.
  The probable cause is a visible `UAC_InputIndicatorOverlayWnd` window before the app's own; the user's Notepad++ on the
  normal desktop has none, so `taskkill` may work there (not tried). The app's windows on this desktop are asked directly
  now, which also leaves copies on other desktops alone.
- Not tried: the user's own desktop, Eclipse, vFlash.
