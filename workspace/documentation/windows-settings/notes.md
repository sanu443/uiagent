# Windows Settings

- Executable: the URI `ms-settings:` (a page: `ms-settings:display`). `SystemSettings.exe` run directly opens no window.
- Window: title `Settings`, class `ApplicationFrameWindow`, owned by `ApplicationFrameHost.exe` (the UWP frame).
  The page itself is a child `Windows.UI.Core.CoreWindow` owned by `SystemSettings.exe`.

## Limit found 2026-12-14: the page content is not visible to UI Automation from this PC

Settings is a UWP/XAML app, not a classic Win32 window. On 2026-12-14 the frame was found, but its content
pane (the CoreWindow) had **no children** through every client tried, while the window was visible, in the
foreground and not cloaked:

| Client | Settings window |
|---|---|
| pywinauto (native UIA COM) | 0 nodes |
| uiagent .NET bridge (`UIAGENT_BACKEND=bridge`) | 5 nodes: frame, title bar, empty `pane "Settings"` |
| PowerShell `System.Windows.Automation`, raw view | 3 panes, the CoreWindow with no children |

Same day, the same clients read Notepad's whole tree (47+ nodes), and Edge's page content was also empty. So
it is the same family as uiagent's A9 (ASSUMPTIONS.md) and not something a selector can fix. Decision: **don't
change uiagent's architecture for Settings**; record it and move on.

Script `scripts/display/read_main_display.py` (reads Display resolution, orientation, Scale) is written and
fails cleanly at "Read the Settings window" with the reason. Its field names come from the Settings page
labels and are **unverified**. Re-run it from a normal terminal or after a reboot; if the tree appears, check
the labels with `py peek.py "^Settings$" --open ms-settings:display --find "resolution"`.
