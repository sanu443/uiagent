# 01: Run a Script in the background

**What to build:** `uiagent test <app>/<script> --start --background` starts the app on a separate hidden desktop, runs the Script there and reports as usual, while the user keeps working. Notepad++ becomes a registered app in the workspace with a first hand-written Script (new tab, type text, check it).

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The Notepad++ Script passes in the background twice in a row, and an existing or small new Eclipse Script passes once
- [ ] During those runs the foreground window never belongs to the test app and uiagent never moves the cursor (checked by an integration test)
- [ ] `windows`, `snapshot`, `find`, `describe` and `menu` can look at apps on the background desktop
- [ ] If the app is already open on the user's desktop, the run stops with exit 2 and names the flags that answer; nothing is opened there
- [ ] Notepad++ starts with its normal session; Scripts work only in a new tab and leave existing tabs and unsaved notes unchanged
- [ ] What the run started can be closed by a command, and only that; a failed run leaves no hidden app without saying so
- [ ] Without `--background`, behaviour is unchanged
- [ ] Works from source and from the built exe
