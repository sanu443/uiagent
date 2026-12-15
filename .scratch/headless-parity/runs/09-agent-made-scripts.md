# Ticket 09 run report: Claude chats make Scripts for Notepad++ and Eclipse, by commands only

Date: 2026-12-16, 01:15 to 01:43. uiagent from source (not the exe), Notepad++ 8.9.8.1, Eclipse 4.42.0, native UIA client.
Everything went through `uiagent` commands: the tasks are what a user would type (`09/output/t1..t4.txt`), no Script was
written or edited by hand except the one broken on purpose. All commands with exit code and time: `09/commands.tsv`.

**The user's session was locked the whole time.** That decides what the focus and cursor checks are worth (below).

## Setup

- Own data folder, port, GUI map folder and hidden desktop (`UIAGENT_STUDIO_DIR`, `_MODEL_DIR`, `_DOCS_ROOT`, `_MAP_DIR`, `_LOG`,
  `_STUDIO_PORT`, `UIAGENT_DESKTOP=uiagent-t09`); `engine start --background`.
- Notepad++: own settings folder through `new_instance` in the App Model's `profile.json`, an empty folder as playground.
- Eclipse: `open_project` (`-data ${project}`) in `profile.json`; the playground is a copy of the sandbox template in the scratchpad.
  A fresh start = `background close`, delete the copy, copy it again.
- `profile.json` was written by hand: no command writes it.
- "Explore this app first?" was asked for both apps. A short Survey (10 and 8 actions, 71 s and about 200 s, no LLM) gave
  each an App Model, which `script repair` needs.

## Scripts (Claude, model sonnet; one message each)

| Script (`09/scripts/`) | Agent | Tool calls | Passing runs from a fresh app start, no LLM |
|---|---|---|---|
| Notepad++ `new-tab-type-text-close-without-saving` | 58 s | 19 | revision 1: 3 (6.6 s each); revision 5 (repaired): 2 (9.5 s, next to a running Eclipse) |
| Notepad++ `replace-all-in-a-new-tab-then-discard-it` (Replace dialog) | 281 s | 28 | 2 (25.8 s each, second with other values) |
| Eclipse `create-a-project-with-a-saved-text-file-project-` | 97 s | 18 | 2 (63.8 s, 58.6 s, second with other values) |
| Eclipse `check-workspace-text-file-encoding-is-utf-8` (looks only) | 57 s | 9 | 2 (about 30 s); fails when the workspace is ISO-8859-1 |

Times are the Script's own; starting Notepad++ adds about 11 s, Eclipse about 20 s. All four are published. They belong to this
run's playground Projects (`scope: project`, its path is a Parameter default), so they stay here and not in `workspace/apps/`;
making one general is one more request in its chat.

## The separate check

`09/witness/observe.py` ran beside the Scripts on the hidden desktop. It uses plain Win32 (window titles, `WM_GETTEXT` on
the Scintilla window) and neither UIA nor uiagent's reading code. Logs: `09/witness/obs-*.jsonl`.

- New tab: `new 1` (empty), `new 2`, then exactly the given text, the Save question, then `new 1` again, empty. Every run.
- Replace: `one cat, two cats` became `one dog, two dogs`; `red car, blue car, old cart` became `red bus, blue bus, old bust`.
- Eclipse project: the files on disk. `T09Demo/note.txt` = "Written by uiagent", `T09Second/second.txt` = "Second run, 42".
- Eclipse encoding: a second process asked the tree for the encoding box while the dialog was open: `UTF-8`, and
  `ISO-8859-1` in the negative run. The workspace's encoding setting was the same afterwards and no project appeared. One
  settings file did change, `org.eclipse.debug.ui.prefs`: the dark theme's colours, not a setting on the page the Script opens.

## Broken and repaired

1. `script save` of revision 1 with one selector changed: `button "No"` to `button "Discard"`. The Test run failed at step 7, with what was
   expected and found.
2. `script repair` + `chat say ""`: the agent started from the open Save dialog, saw Yes / No / Cancel, tried the fix on the
   live app twice, sent revision 5 (30 s, 7 tool calls).
3. `script publish` was refused ("needs a passing run"), a fresh Test run passed, then publish worked.

**One Copilot turn ran by mistake.** `script repair` makes its chat with the provider in the settings, which is Copilot in a new
data folder. That first repair (revision 3) was also right, but it only read the App Model's files. It was not tested or
published; the Script was broken again (revision 4) and repaired by Claude.

## Focus and cursor

`09/witness/sampler.py`: every 50 ms the foreground window's process and the cursor, every second the desktop of each
Notepad++ / Eclipse window. 32,268 samples, largest gap 0.14 s. The first 30 s (engine not started yet) were an earlier try.

| | |
|---|---|
| Shown | No Notepad++ or Eclipse window was seen on the user's desktop in the once-a-second list; all were on `uiagent-t09`. The whole flow works in a locked session |
| **Not shown** | Focus and cursor. In a locked session Windows reports no foreground window and refuses the cursor position: all 32,268 samples are blind. "0 cursor moves" in the log means nothing |
| Known from ticket 01 | A process on the hidden desktop can't move the cursor (`test_the_hidden_desktop_has_no_input`) |

The integration tests' `Watch` passed in this state: its foreground set was `{""}` and its cursor stayed at (0, 0). It now
fails and says that the session was locked. **Runs of tickets 04, 06 and 08 late on 2026-12-15 may have passed unseen in the same
way**; when the session was locked is not known. Rerun one with the session unlocked.

## Problems in uiagent, fixed test-first

| Problem | Fix |
|---|---|
| An Exploration started a closed app plainly: Eclipse stopped at its launcher, which offers the user's own workspace, and the job failed after 78 s | It starts the app on its playground with the profile's start command, as a Test run does (`studio/jobs.py`) |
| `ui_batch` / `ui_wait` failed with a COMError right after a dialog closed (twice in the Replace chat, which then avoided `click` on No) | `Session.expect` reads again until its timeout; an unreadable tree never counts as `gone` |
| `script compare` showed no difference when only a selector changed, so the repair was invisible | The step is shown with what differs |
| `Watch` passed while the session was locked | It fails |

## Found, not fixed

- `script repair` takes the provider from the settings, not from the Script's earlier chat, and has no `--provider`.
- A failed run leaves the app where it stopped. With the Save question open, `background close` did not close Notepad++ in two
  tries; `--force` did. Eclipse with Preferences open needed two.
- The agent could not write a Screen card for the Replace dialog: the short Survey never opened it.

## User data afterwards

- `%APPDATA%\Notepad++`: every file identical. Eclipse's two user workspaces: unchanged.
- Eclipse itself had added this run's workspace to `~\.eclipse\org.eclipse.oomph.setup\setups\locations.setup` and 8 logs to its
  `configuration` folder. Exactly those were removed; the configuration is identical again, the list has its old size (its old
  content was not kept to compare). Entries of earlier runs are still in that list.
- All test data is in the session scratchpad (`t09`).
