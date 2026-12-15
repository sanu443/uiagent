# 03: Headless right-click context menus

**What to build:** A way to open a control's context menu and choose an item without the physical mouse, where the app allows it. The Eclipse task needs one (New → Folder in the Project tree). The likely general path: ask the control for its context menu (a UIA pattern if present, else a window message such as `WM_CONTEXTMENU` or Shift+F10 posted to the window), then read the popup's native menu (`#32768`) the same way the menu bar is read today, and post the command. If no headless path works, the step falls back by input policy and the limit is measured and written down.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-15)

- [x] Eclipse: New → Folder from the Project tree's context menu on a project in the Sandbox workspace runs headless, or the reason it can't is recorded with what was tried
- [x] Excel: a cell's context menu is tried too, so the result says whether the technique is general (Excel's menus are not Win32 popups)
- [x] The action reports the method it used; the MCP tool descriptions, `INSTRUCTIONS` and README's tool table are updated if behaviour changed
- [x] Unit tests on fake trees for the new action path; the full unit suite passes
- [x] limitations.md and ASSUMPTIONS A2 say which kinds of context menu work headless

## Comments

2026-12-15. `uiagent/contextmenu.py`, the `context_menu` action (`ui_act`) and Script step (`{"do": "context_menu", "target": ..., "value": "New > Folder"}`), `context_menu` on both real Backends.

- **Eclipse** (sandbox instance on a fresh copy of the template workspace, native UIA client): `WM_CONTEXTMENU` (lParam -1, the keyboard form; it must be a 64-bit -1, not 0xFFFFFFFF) to the Package Explorer tree opened the project's `#32768` popup in 0.3 s with no foreground change. `MN_GETHMENU` gave the HMENU; `New` was filled by `WM_INITMENUPOPUP` to the shell (19 items, Folder among them); Escape closed the popup; `WM_COMMAND` to the shell opened "New Folder". As a Script step through `script.run`: context menu → New Folder → name `docs` → Finish → `treeitem "Probe1" >> treeitem "docs"` exists, 9 steps in 14.5 s, folder on disk.
- **Excel** (separate `/x` instance): the cell's nearest handle in the UIA tree is `XLDESK`, and the grid (`EXCEL7`) ignores `WM_CONTEXTMENU`, posted or sent. Posting the Apps key (`WM_KEYDOWN`/`WM_KEYUP` `VK_APPS`) to the grid opened the cell menu, which shows in the UIA tree (no `#32768`). So `choose` tries the Apps key to the thread's focus window (`GetGUIThreadInfo`) second; the UIA route then invoked "Insert..." and the Insert dialog opened. 12 s for the step (Excel snapshots are slow).
- The method is in the result: `context_menu:wm_contextmenu+native_menu:wm_command`, `context_menu:vk_apps+uia`, or `context_menu:keys:shift+f10+…` (keyboard policy only).
- Environment note: Bitdefender removed the locally built `uia_bridge/bridge.exe` during this work and now refuses to let it be written again (Access denied on that exact name only). Everything here ran on the native client, which works today (A9). Restoring the bridge needs a Bitdefender exclusion, which only the user can add.