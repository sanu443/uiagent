# Notepad++: notes for Scripts

Notepad++ 8.9.8.1 at `C:\Program Files\Notepad++\notepad++.exe`. Verified 2026-12-15 on the native UIA client, input policy `no-input`, on
the hidden desktop (`--background`).

- **It opens with the user's own session**: their files and unsaved notes. Work only in a new tab. Single instance: a
  second start goes to the open one; `-multiInst -nosession -settingsDir=${own_settings}` (`profile.json` `new_instance`) starts a separate, empty one with
  uiagent's own settings folder (without `-settingsDir` it would read and write the user's).
- The text area is a `pane` of class `Scintilla` with no UIA actions; its whole text is the pane's **name**. `type` into
  it works (posted `WM_CHAR`), `set_value` doesn't. One pane serves all tabs: it holds the selected tab's text.
- A nameless "Input Indicator overlay window" `pane` can come first in the tree: never use a bare `pane:nth(0)`.
- Menus are native: `File > New`, `File > Close`. Toolbar buttons have no names.
- The title is `[*]<tab> - Notepad++`, `*` when it has unsaved text. An empty new tab is `new <n> - Notepad++`.
- Closing a tab with unsaved text asks in `window "Save"`: `button "No"` drops it.
- Closing the whole app asks nothing: unsaved tabs are kept in `%APPDATA%\Notepad++\backup` for the next start.
- **Survey it with its own settings folder.** A Survey types into dialog fields to measure them, and Preferences apply
  at once, so they would change the user's settings. Put
  `{"new_instance": ["${app_exe}", "-multiInst", "-nosession", "-settingsDir=<an existing empty folder>"]}` in the
  App Model's `profile.json` and start the Exploration with `--new-instance` (it needs an engine in the background).
- **A new settings folder looks for updates**: some seconds after the start `Notepad++ Update Available` (process `GUP.exe`)
  can open and disable the main window. `uiagent background close` then closes only that dialog (exit 2); a second one closes
  the app. `<GUIConfig name="noUpdate">yes</GUIConfig>` in the folder's `config.xml` turns the check off.

- **Replace dialog** (`Search > Replace...`, `window "Replace"`, 2026-12-16): `edit "Find what:"` and `edit "Replace with:"` take
  `set_value`; `radio "Normal"`, the checkboxes and `button "Replace All"` work. It keeps the words and options of the
  last search, and Regular expression mode disables `Match whole word only`: select Normal first, then set every option.
- `text "length: 0    lines: 1"` (status bar, four spaces) and `window[name^="new "]` together mean an empty untitled tab.

## Scripts

- `new-tab`: File > New, type `text`, check it, File > Close, No. Every step that types or closes first checks that the
  tab shown is the empty new one, or holds exactly the typed text, so a user's tab is never touched. What can stay
  behind: the selected tab may differ from before, and Notepad++ sometimes leaves its automatic backup file of the closed
  test tab in `backup\` (not in the session, so it never opens again).
