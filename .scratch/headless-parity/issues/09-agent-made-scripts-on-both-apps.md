# 09: Agent-made Scripts on Notepad++ and Eclipse

**What to build:** Proof on real apps: a Claude chat, driven only by commands, creates, tests and publishes basic Scripts for Notepad++ and Eclipse, all in the background.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 03 (Drive any app from the terminal), 06 (Full Script running from the terminal), 08 ("Explore this app first?")

**Status:** done (2026-12-16)

- [x] Notepad++: at least two published Scripts, one typing text in a new tab and one using a dialog such as Find/Replace
- [x] Eclipse: at least one published Script that makes a small change in a workspace, plus one that only opens and checks something
- [x] Each Script passes twice from a fresh app start with no LLM, and a separate read-only check confirms the result
- [x] One Script is broken on purpose, then repaired through the repair flow
- [x] The focus and cursor checks from ticket 01 hold for the whole session
- [x] Commands used, timings and problems are in a report in this feature's `runs/` folder; new limits are in the limitations guide
- [x] Scripts remove the test data they create, or say what they leave; existing user files and tabs are unchanged

## Comments

### 2026-12-16, run from source

Report, commands, transcripts and logs: [runs/09-agent-made-scripts.md](../runs/09-agent-made-scripts.md).

**Checked**

- Four Scripts, each written by a Claude (sonnet) chat from one message and published unedited: Notepad++ new tab and Replace dialog,
  Eclipse project with a saved file and an encoding check that changes nothing. Each passed twice from a closed app
  (`started_app` in every run record).
- The results were confirmed by a separate Win32 reader (Notepad++), the files on disk (Eclipse project) and a second process reading the
  tree plus the settings file (Eclipse check, which also fails on a workspace with another encoding).
- A Script broken on purpose, repaired by Claude through `script repair`; Publish refused until a run had passed.
- The Eclipse project Script leaves its project and says so in its title; the others leave nothing.

**Not verified: focus and cursor.** The user's session was locked for the whole run, and Windows then reports neither: every sample
is blind. Only this is known: no test app window was seen on the user's desktop (listed once a second). Repeat a run with the session unlocked.

**Decisions and fixes**

- `Watch` (`tests/integration/test_background.py`) now fails in a locked session. Before, it passed without having seen anything, so
  late runs of earlier tickets may have done the same.
- An Exploration starts a closed app on its playground Project when the profile has a start command.
- `ui_wait` / `ui_verify` / `ui_batch` go on through a read that fails while a window closes.
- `script compare` shows a changed selector under unchanged step words.
- The Scripts stay in `runs/09/scripts/`, not in `workspace/apps/`: they are specific to this run's playgrounds.

**Found, not fixed**

- `script repair` uses the provider in the settings (Copilot in a new data folder), not the Script's earlier chat's. One Copilot turn
  ran by mistake because of that; its revision was not published. Set `settings set provider=claude` first.
- `background close` may need a second try or `--force` while a dialog is open.
- Not run with the built exe (ticket 10).

### 2026-12-16, focus and cursor with the session unlocked

`tests/integration/test_agent_made_scripts.py` runs the four Scripts twice each from a fresh app start, with no LLM, while the foreground
window and the cursor are watched. Passed from source: neither app was ever in the foreground and no cursor move came without input. The
chats that made the Scripts were not repeated under the watch; their app work goes through the same MCP server on the hidden
desktop, which `test_mcp_background.py` runs.

Earlier that day two other real-app tests failed on cursor moves of 1 or 2 pixels with no input noted. Cause not proven: uiagent has no code that
moves the cursor under the `headless` policy, a process on the hidden desktop can't (`test_the_hidden_desktop_has_no_input`), and neither a 5-minute
watch with no test running nor two later rounds of all real-app tests (source and exe) showed it again. `Watch` now reports how long
after the last input such a move came.

The two open findings above are fixed: `script repair` keeps the provider of the Script's last chat, and `background close` closes a dialog,
then the app.
