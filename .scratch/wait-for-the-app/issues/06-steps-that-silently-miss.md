# 06: A step that can't match or had no effect doesn't cost 10 s or say ok

**What to build:** The user's draft "Create hello.txt" (its step list is in `tests/fixtures/` after this ticket) passes as written.

Shared decisions: [speed addendum](../speed.md), decision 6 and "What was measured".

**Blocked by:** None (can start immediately). Ticket 07 owns `Runner`'s reads and `scope.py`'s reading: change them here only where wildcards need it.

**Status:** resolved

- [x] `window "*new* - Notepad++*"` matches as decision 6 says, the same through `select`, `Index` and `scope.window_step`. `window "*new 1 - Notepad++"` doesn't match the saved tab
- [x] `[label="File name:"]` matches the label "File name", and the other way round, for `=`
- [x] `type` on a top-level window goes to the control that has the keyboard focus inside it (the window's thread, no focus change). If there is none, the step fails and says to name the control
- [x] `set_value` on a file dialog's file name is the name the dialog uses. If the value can't be made to hold, the step fails. Check also an existing name, a full path, and Open dialogs
- [x] A step whose target wasn't found names the nearest controls of that role (at most 3) in its error, so that the agent repairs the selector
- [x] Saving a Script refuses a name with `*` outside a window step when it can only be meant as a wildcard, or warns: choose what can't break a published Script, and say which here
- [x] Unit tests that fail first, and the draft run on Notepad++ on a hidden desktop with its own settings folder and a temporary Documents folder
- [x] Documentation updated: selector tables (README, manual, MCP instructions, Studio's prompt), limitations

## Comments

2026-12-17, implementer (branch `wait-for-the-app-wfa-06`):

- **Evidence.** `tests/integration/test_hello_draft.py` (`UIAGENT_BACKGROUND=1`), Notepad++ on a hidden desktop, own settings,
  `DOCUMENTS` set to a temporary folder: the draft passes as written 5 of 5 (median 4.5 s, 4.5 to 7.7 s, other suites
  running), each time with `hello.txt` = "Hello world" and no other file. Also an existing name (Confirm Save As, then
  overwritten), an Open dialog by its edit and by its combo box, and `type` on the main window while the dialog has the
  focus: refused. The new unit tests fail on the baseline (18 in the three files that can be imported there).
- **The draft also needed `${env.DOCUMENTS}`**, which nothing in uiagent knew: it was typed literally. Added, for five
  folders only (`script.FOLDERS`: DOCUMENTS, DESKTOP, DOWNLOADS, USERPROFILE, TEMP; an environment variable of that name, else
  Windows' known folder). Any other `${env.X}` is refused on save and fails its step in an older Script, because the
  environment holds tokens and a Script can come from elsewhere.
- **Save As keeps its own copy of the name**: ValuePattern changes only what the box shows. `uiagent/filedialog.py` types over
  it and reads it back (0.2 s for 90 characters); Open dialogs go the same way. The Backend's `act` answers `"held"`, so the
  Runner doesn't read it back a second time (an Open dialog's combo box shows no value and was typed 4 times).
- **Wildcards** are an operator of their own (`selector.WILD`), set while parsing, so `select`, `Index` and `scope.window_step`
  share one match. `window[name="a*b"]` stays exact. The preview's danger check looked windows up by exact title and
  would have missed a dangerous step behind a wildcard: it matches them now (`selector.title_matches`).
- **Decision, a `*` outside a window step: warn, not refuse.** Such a name can be real (`*.*`, `*new 1`, `Password*`), and a
  refusal would stop a published Script from being saved again or imported. `warnings` in the Script's answer, printed by
  `script save`; only stars that can hardly be part of a name. A step that fails on any such star says so in its error.
  Studio's GUI and the chat agent don't show the warnings; the agent reads the rule in its prompt and the hint in the error.
- **Not covered**: `keys` on a window still goes to the frame (accelerators and Escape are handled there). File dialogs of apps
  other than Notepad++ were not tried. On the user's own desktop an app in the background may have no focus: then `type` on
  the window fails with the new words (not tried there).
