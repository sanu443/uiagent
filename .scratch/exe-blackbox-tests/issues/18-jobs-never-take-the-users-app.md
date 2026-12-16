# 18: A job never takes the user's own app

**What to build:** Work that an engine does by itself (an Exploration or Survey, a chat's agent acting, a Script run started through the engine) never attaches to an app the user has open on their own desktop, and never starts an app with the user's own settings, unless the user said so explicitly.

Shared decisions: [spec](../spec.md). Found by ticket 07: an engine started by a command runs on the user's desktop; a Survey through it attached to the user's open Notepad++, and without a playground Project it started Notepad++ plainly with the user's settings, ignoring `profile.json`. One such Notepad++ was left running on the user's desktop.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] A job that would attach to an app open on the user's desktop stops before touching it, with exit 2 (or the page's question) naming the flags that answer it, the same way `test` does today (`--use-open`, `--new-instance`, `--background`)
- [ ] A job that starts an app uses the app's profile (its own settings, a playground Project) or says why it can't, and never the user's settings silently
- [ ] An engine started by a command from a background context runs its jobs on the hidden desktop; how an engine's desktop is chosen and shown (`engine status`) is documented
- [ ] `chat new APP --playground` without a playground Project names `project import APP FOLDER --playground` instead of an HTTP route
- [ ] Unit tests on faked desktops cover each case; a black-box test shows that a Survey with the user's Notepad++ open leaves it alone (the test opens its own "user" Notepad++ with its own settings as the stand-in)
- [ ] The manual's EXPLORATION, BACKGROUND and RULES FOR THE AGENT sections, `docs/background.md` and the limitations guide say it
