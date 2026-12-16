# Windows 11 Notepad: notes for Scripts

Notepad 11.2609.11.0 (Store app, WinUI 3; `C:\Windows\System32\notepad.exe` starts it). Verified 2026-12-16 on the
native UIA client, input policy `no-input` only: no keyboard, no mouse, no focus change.

## Windows

- Main window title: `<tab name> - Notepad` (`*` in front while modified). `app.json` matches ` - Notepad$`.
- Tabs: `tabitem "<name>. Modified."` / `"<name>. Unmodified."`; the active one is `:selected`. A selector for the
  state: `tabitem[name$=". Modified."]:selected`.
- Closing the last tab closes the window. A tab whose text was emptied is "Unmodified" and closes with no prompt:
  that is how a test leaves no restored tab behind (Notepad restores open tabs on the next start).

## What works

| Task | Selector / step | Method |
|---|---|---|
| New tab | `button#AddButton` | Invoke |
| Write the whole text | `document "Text editor"` (RichEdit) | ValuePattern; reads `\n` back as `\r` |
| File menu | `click menuitem#File` | UIA Expand (WinUI `MenuBarItem`, about 2 s), no native menu bar |
| Menu items | `menuitem "Save as"` (also `Save`, `Open`, `New tab`, …), under `pane "PopupHost"` | Invoke |
| Save as dialog | `window "Save as" >> combobox "File name:" >> edit`, `button "Save"`, `button "Cancel"` | as in Excel: `set_value ""`, then `type` the full path |
| Close a tab | `tabitem:selected >> button#CloseButton` | Invoke |

## Gotchas

- For about 0.5 s after "Add New Tab" the tree still shows the old tab's editor; a write then is lost. uiagent's
  Runner reads a written field back and writes again while it is empty (uiagent `docs/limitations.md`).
- An exact `expect` on the editor's value fails for text with line breaks (`\r`); check the tab state instead.
- The File flyout's items are marked offscreen while Notepad is in the background: `snapshot --offscreen` shows them.

## Scripts

- `save-a-note` (step list, verified 2026-12-16): a new tab, the `text`, File > Save as, the full `path` typed into
  the file name box, Save; done when the tab is "Unmodified". 14 checks in about 19 s. Passed twice: once started
  by `py -m uiagent test notepad/save-a-note --start` with Notepad closed, once by `py run.py notepad save-a-note`
  with Notepad open on another document; the file on disk held the text both times. Limits: the file must not exist
  yet (Notepad then asks to replace it); the default path is in `%LOCALAPPDATA%\uiagent\sandbox\notepad-playground`.
