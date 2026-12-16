# Eclipse IDE: notes for Scripts

Eclipse Platform 4.42.0 (with JDT) at `C:\Users\Administrator\tools\eclipse\eclipse.exe` (SWT). Verified 2026-12-15 on the native
UIA client (`UIAGENT_BACKEND` unset), input policy `no-input` only: no keyboard, no mouse, no focus change. Source: ticket 06 of
`.scratch/agent-authored-scripts/` (report in its `runs/eclipse-06.md`). Older facts: the repo's `recipes/eclipse_*.json`.

## Windows and Projects

- The main window's UIA Name is **"Eclipse SDK"**; only its Win32 caption shows the workspace:
  `<workspace folder> - [<project>/<file> - ]Eclipse IDE`. Attach and match on the caption (`^<folder> - `).
  Studio reads the caption too for "which Project is open".
- A workspace is a Project; start on one with `eclipse.exe -data <folder> -nosplash` (`apps/eclipse/profile.json`
  `open_project`). About 30-40 s until the window is up.
- Sandbox: a fresh copy of `%LOCALAPPDATA%\uiagent\sandbox\eclipse-template` (Welcome closed, Package Explorer open).
  Plain file copies; a fresh start = stop that Eclipse by pid, delete the copy, copy again.
- Two Eclipse instances side by side work, each with its own workspace. Never act on one you didn't start.

## What works (method per technique)

| Task | Selector / step | Method |
|---|---|---|
| New Java Project / Package / Class / Folder / File | `menu` `File > New > Java Project` (`Package`, `Class`, `Folder`, `File`) | native menu, `WM_COMMAND` (about 1 s) |
| Right-click a tree item | `context_menu` on `tab "Package Explorer" >> treeitem "ScriptDemo"`, `New > Folder` | `WM_CONTEXTMENU` + native popup (4.5 s); not needed when File > New has the item |
| Fill a wizard field | `window "New Java Class" >> edit "Name:"` (`Package:`, `Source folder:`, `Folder name:`, `File name:`, `Enter or select the parent folder:`) | ValuePattern |
| Tick / untick | `checkbox "public static void main(String[] args)"`, `checkbox "Create module-info.java file"` | Toggle |
| Finish | `window "…" >> button "Finish"`, then `wait` the window `gone` | Invoke |
| Select / expand in the tree | `tab "Package Explorer" >> treeitem "src"`; `expand` the project | SelectionItem / ExpandCollapse |
| Write a file's whole text | `window "Eclipse SDK" >> pane "Main.java" >> edit` (the StyledText editor) | ValuePattern: replaces the whole text |
| Save | `button "Save (Ctrl+S)"` (toolbar) | Invoke |
| Plain project | `File > New > Project...`, expand and select `treeitem "General" >> treeitem "Project"`, `button "&Next  "`, `edit "Project name:"` | UIA patterns (2026-12-16) |
| Read a setting | `Window > Preferences...`, `treeitem "General" >> treeitem "Workspace"`, `group "Text file encoding" >> combobox` value, `button "Cancel"` | UIA patterns (2026-12-16) |

## Gotchas

- **New Java Project:** with "Use default location" ticked, `edit "Location:"` is disabled; `set_value` on it fails
  (read-only). Don't set it: the default location (`<workspace>/<name>`) is what a Script wants. Typing the workspace
  folder itself makes Finish stay disabled (the location overlaps the workspace). Both agents unticked "Create
  module-info.java file" so the project holds only what was asked.
- **New Package / Class prefill from the tree selection.** Select the right tree item first (`src`, the package),
  or, more robust, type `<project>/src` into `Source folder:` and the package into `Package:` (the Claude-made
  Script does both).
- The Package Explorer shows packages flat (`app`, `app.util` side by side under `src`) and expands what a wizard
  created; `treeitem "src" >> treeitem "app.util" >> treeitem "Text.java"` finds a class.
- Only the active editor's text is in the UIA tree (other editor tabs are just `tabitem`s): check another file's
  text by activating its tab, or on disk.
- A greeting with `"` or `\` would break the Java string in `Main.java`: the Scripts don't escape it.
- Transient reads: while an editor opens the snapshot can come back with no window, and while a dialog closes UIA can
  raise COMError ("Unspecified error"). The Script runner retries both up to the step timeout (fixed 2026-12-15).
- Run time: 58 steps in 110-135 s (about 2 s a step; each step snapshots the whole app at least twice).

## Scripts

- `forta-stiinta` (step list, written by Claude Code, verified 2026-12-15): in the open workspace, a Java project
  (`project_name`, default `FortaStiinta`, no module-info), then class `<package>.<class_name>` (defaults `app.Main`)
  with a main method whose body prints `message` (default `Forta Stiinta`), saved. 20 steps, about 40 s. Uses only the
  selectors in the table above (New Java Project / Class wizards, the StyledText editor `pane "<Class>.java" >> edit`,
  toolbar Save). Passed twice on a fresh copy of the template workspace: once right after Eclipse started, once with
  the first run's editor still open (second project name); the saved file compiled and printed `Forta Stiinta`.
  Limits: the Java project must not exist yet (the wizard's Finish stays disabled); `message` is not escaped
  (no `"` or `\`).
- `new-project-wizard` (step list, verified 2026-12-15 on the hidden desktop, 22 s): starts from a **closed** Eclipse,
  presses Launch in "Eclipse IDE Launcher" (the workspace it offers), opens File > New > Project... and cancels. It fails
  at its first step when Eclipse is already up. `WM_CLOSE` on the workbench ended Eclipse with no question, and its
  WebView2 helper processes with it.
