# Notepad++ walkthrough: real output, 2026-12-18

Captured on the home PC from source (`py -m uiagent call … --background --session npp-lesson`, `UIAGENT_LOG=off`).
Notepad++ ran on uiagent's hidden desktop, so nothing appeared on screen and no mouse, keyboard or focus was used.
Lessons and the presentation quote from this file. Re-create it with the commands below (PowerShell or Git Bash).

## 0. Start Notepad++ and attach

```
py -m uiagent call ui_start --app notepad-plus-plus --no-explore --background --session npp-lesson
```
```
{"pid": 19892, "process": "notepad++.exe", "window": "new 1 - Notepad++", "started": true, ...}
```

## 1. What uiagent sees: `ui_snapshot --interactive-only --max-nodes 60`

Note the 32 toolbar buttons with **no name**: Notepad++'s toolbar tells UI Automation nothing about them.

```
[app] app "notepad++.exe"
  [e4] window "new 1 - Notepad++"
    [e5] pane [class="Scintilla"]
    [e6] tab "Tab"
      [e7] tabitem "new 1" {selected}
    [e17] button
    [e18] button
    [e19] button {disabled}
    [e20] button {disabled}
    [e21] button
    [e22] button
    [e23] button
    [e24] button
    [e25] button
    [e26] button
    [e27] button {disabled}
    [e28] button {disabled}
    [e29] button
    [e30] button
    [e31] button
    [e32] button
    [e33] button
    [e34] button
    [e35] button
    [e36] splitbutton
    [e37] button
    [e38] button
    [e39] button
    [e40] button
    [e41] button
    [e42] button
    [e43] button {disabled}
    [e44] button
    [e45] button {disabled}
    [e46] button {disabled}
    [e47] button
    [e48] button {disabled}
    [e49] titlebar #TitleBar value="new 1 - Notepad++"
      [e50] menubar "System" #SystemMenuBar
        [e51] menuitem "System" {collapsed}
      [e52] button "Minimize" #Minimize-Restore
      [e53] button "Maximize" #Maximize-Restore
      [e54] button "Close" #Close
    [e55] menubar "Application" #MenuBar
      [e56] menuitem "File" {collapsed}
      [e57] menuitem "Edit" {collapsed}
      [e58] menuitem "Search" {collapsed}
      [e59] menuitem "View" {collapsed}
      [e60] menuitem "Encoding" {collapsed}
      [e61] menuitem "Language" {collapsed}
      [e62] menuitem "Settings" {collapsed}
      [e63] menuitem "Tools" {collapsed}
      [e64] menuitem "Macro" {collapsed}
      [e65] menuitem "Run" {collapsed}
      [e66] menuitem "Plugins" {collapsed}
      [e67] menuitem "Window" {collapsed}
      [e68] menuitem "?" {collapsed}
      [e69] menuitem "＋"
      [e70] menuitem "▼" {collapsed}
      [e71] menuitem "✕"
# native menu bar: read it with ui_menu / menu(path), fire an item with act(action="menu", value="File > ...") (no focus or mouse needed)
```

## 2. The File menu, read without opening it: `ui_menu --path File`

```
{
 "path": "File",
 "item": "File ›",
 "items": "New <Ctrl+N>\nOpen... <Ctrl+O>\nOpen Containing Folder ›\nOpen in Default Viewer {disabled}\nOpen Folder as Workspace...\nReload from Disk {disabled} <Ctrl+R>\nSave {disabled} <Ctrl+S>\nSave As... <Ctrl+Alt+S>\nSave a Copy As...\nSave All {disabled} <Ctrl+Shift+S>\nRename...\nClose <Ctrl+W>\nClose All <Ctrl+Shift+W>\nClose Multiple Documents ›\nMove to Recycle Bin {disabled}\nLoad Session...\nSave Session...\nPrint... <Ctrl+P>\nPrint Now\nExit <Alt+F4>"
}
```

## 3. `ui_act --action menu --value "File > New"`

```
{
 "ok": true,
 "action": "menu",
 "method": "native_menu:wm_command",
 "target": "menu 'File > New'",
 "selector": null,
 "menu_item": "New <Ctrl+N>",
 "changes": [
  "+ [e72] tabitem \"new 2\" {selected}",
  "~ [e4] window \"new 1 - Notepad++\"  ->  window \"new 2 - Notepad++\"",
  "~ [e7] tabitem \"new 1\" {selected}  ->  tabitem \"new 1\"",
  "~ [e49] titlebar #TitleBar value=\"new 1 - Notepad++\"  ->  titlebar #TitleBar value=\"new 2 - Notepad++\""
 ]
}
```

## 4. `ui_act --target 'window "new 2 - Notepad++" >> pane[class="Scintilla"]' --action type --value "Hello from uiagent"`

```
{
 "ok": true,
 "action": "type",
 "method": "wm_char",
 "target": "[e5] pane [class=\"Scintilla\"]",
 "selector": "pane[class=\"Scintilla\"]",
 "changes": [
  "~ [e4] window \"new 2 - Notepad++\"  ->  window \"*new 2 - Notepad++\"",
  "~ [e5] pane [class=\"Scintilla\"]  ->  pane \"Hello from uiagent\" [class=\"Scintilla\"]",
  "~ [e10] text \"length: 0    lines: 1\"  ->  text \"length: 18    lines: 1\"",
  "~ [e11] text \"Ln: 1    Col: 1    Pos: 1\"  ->  text \"Ln: 1    Col: 19    Pos: 19\"",
  "~ [e19] button {disabled}  ->  button",
  "~ [e20] button {disabled}  ->  button",
  "~ [e27] button {disabled}  ->  button",
  "~ [e49] titlebar #TitleBar value=\"new 2 - Notepad++\"  ->  titlebar #TitleBar value=\"*new 2 - Notepad++\""
 ]
}
```

## 5. `ui_find --selector 'pane[class="Scintilla"]'` (the editor has no actions: no Value pattern)

```
[
 {
  "line": "[e5] pane \"Hello from uiagent\" [class=\"Scintilla\"]",
  "selector": "pane[class=\"Scintilla\"]",
  "ref": "e5",
  "role": "pane",
  "name": "Hello from uiagent",
  "id": "",
  "class": "Scintilla",
  "value": null,
  "label": "",
  "title": null,
  "states": [],
  "actions": [],
  "rect": [
   10,
   102,
   1014,
   667
  ]
 }
]
```

## 6. `ui_read` of the editor

```
Hello from uiagent
```

## 7. `ui_describe --target 'tabitem "new 2"'`

```
{
 "element": "[e72] tabitem \"new 2\" {selected}",
 "selector": "tabitem \"new 2\"",
 "window": "*new 2 - Notepad++",
 "path": "[e4] window \"*new 2 - Notepad++\" > [e6] tab \"Tab\"",
 "label": null,
 "actions": [
  "click",
  "select"
 ],
 "states": [
  "selected"
 ],
 "value": null,
 "help": null,
 "class": "",
 "framework": "",
 "rect": [
  105,
  78,
  200,
  100
 ],
 "siblings": [
  "[e7] tabitem \"new 1\""
 ],
 "children": []
}
```

## 8. A wrong selector: `ui_act --target 'button "Save"' --action click --timeout 1`

```
TargetError: nothing matches 'button "Save"'. Did you mean:
  [e52] button "Minimize" #Minimize-Restore
  [e53] button "Maximize" #Maximize-Restore
  [e54] button "Close" #Close
```

## 9. `ui_act --action menu --value "File > Close"` (opens the Save question)

```
{
 "ok": true,
 "action": "menu",
 "method": "native_menu:wm_command",
 "target": "menu 'File > Close'",
 "selector": null,
 "menu_item": "Close <Ctrl+W>",
 "changes": [
  "+ [e73] window \"Save\" (+7 inside)",
  "~ [e4] window \"*new 2 - Notepad++\"  ->  window \"*new 2 - Notepad++\" {disabled}"
 ],
 "opened": {
  "Save": "[e73] window \"Save\"\n  [e74] button \"Yes\"\n  [e75] button \"No\"\n  [e76] button \"Cancel\"\n  [e79] titlebar #TitleBar value=\"Save\"\n    [e80] button \"Close\" #Close"
 }
}
```

## 10. `ui_act --target 'window "Save" >> button "No"' --action click`

```
{
 "ok": true,
 "action": "click",
 "method": "invoke",
 "target": "[e75] button \"No\"",
 "selector": "button \"No\"",
 "changes": [
  "- [e73] window \"Save\"",
  "- [e72] tabitem \"new 2\" {selected}",
  "~ [e4] window \"*new 2 - Notepad++\" {disabled}  ->  window \"new 1 - Notepad++\"",
  "~ [e5] pane \"Hello from uiagent\" [class=\"Scintilla\"]  ->  pane [class=\"Scintilla\"]",
  "~ [e7] tabitem \"new 1\"  ->  tabitem \"new 1\" {selected}",
  "~ [e10] text \"length: 18    lines: 1\"  ->  text \"length: 0    lines: 1\"",
  "~ [e11] text \"Ln: 1    Col: 19    Pos: 19\"  ->  text \"Ln: 1    Col: 1    Pos: 1\"",
  "~ [e19] button  ->  button {disabled}",
  "~ [e20] button  ->  button {disabled}",
  "~ [e27] button  ->  button {disabled}",
  "~ [e33] button  ->  button {disabled}",
  "~ [e34] button  ->  button {disabled}",
  "~ [e49] titlebar #TitleBar value=\"*new 2 - Notepad++\"  ->  titlebar #TitleBar value=\"new 1 - Notepad++\""
 ]
}
```

## 11. Clean up

```
py -m uiagent session detach npp-lesson     # detached npp-lesson; notepad++.exe stays open
py -m uiagent background close 19892        # closed notepad++.exe (pid 19892)
```
