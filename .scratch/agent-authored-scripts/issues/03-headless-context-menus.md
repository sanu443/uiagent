# 03: Headless right-click context menus

**What to build:** A way to open a control's context menu and choose an item without the physical mouse, where the app allows it. The Eclipse task needs one (New → Folder in the Project tree). The likely general path: ask the control for its context menu (a UIA pattern if present, else a window message such as `WM_CONTEXTMENU` or Shift+F10 posted to the window), then read the popup's native menu (`#32768`) the same way the menu bar is read today, and post the command. If no headless path works, the step falls back by input policy and the limit is measured and written down.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Eclipse: New → Folder from the Project tree's context menu on a project in the Sandbox workspace runs headless, or the reason it can't is recorded with what was tried
- [ ] Excel: a cell's context menu is tried too, so the result says whether the technique is general (Excel's menus are not Win32 popups)
- [ ] The action reports the method it used; the MCP tool descriptions, `INSTRUCTIONS` and README's tool table are updated if behaviour changed
- [ ] Unit tests on fake trees for the new action path; the full unit suite passes
- [ ] limitations.md and ASSUMPTIONS A2 say which kinds of context menu work headless
