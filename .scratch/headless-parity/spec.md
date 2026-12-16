# Headless parity: everything Studio does, from the exe alone

**Goal (user, 2026-12-15):** an agent with only `uiagent.exe` and `AGENT_MANUAL.md` can do and test everything the
Studio GUI does: chat with an agent, create Scripts, run them, attach to an app and use its accessibility tree,
and use the MCP server. Test apps: Notepad++ and Eclipse, started as they are (no sandbox), in the background,
never taking the user's mouse or focus.

Tickets: [issues/](issues/), numbered in dependency order.

## Decisions

- **Commands, not a new language.** Subcommands of the exe, exit codes, and JSON output on request.
- **Studio's server stays the only engine.** Commands call the HTTP routes the page uses, and start the engine
  without a window when none is running.
- **`--background`** runs the process that starts and drives the app on a separate Win32 desktop. Child processes
  inherit the desktop, so an engine started there should put its apps and MCP servers there too.
- **App already open on the user's desktop:** stop and ask (exit 2, naming the flag that answers). A window cannot
  move between Win32 desktops, and a single-instance app may hand the start over to the open one.
- **A parity test** compares the routes the page calls with the commands. Its list of missing commands only shrinks.
  Native file pickers and "open the folder in Explorer" are the only permanent exceptions: commands take and print paths.
- **External dependency:** chat needs the Claude or Copilot CLI installed and signed in. Nothing else may be needed.
- On the home PC, chats are tested with Claude, not Copilot.
- Each ticket updates `AGENT_MANUAL.md`, the owning guide, the file map and the tests for what it changes.

## Evidence: hidden desktop probe (2026-12-15, throwaway code, run from source)

`CreateDesktopW(name, ..., GENERIC_ALL)`, then `CreateProcessW` with `STARTUPINFO.lpDesktop = name` for a Python
worker that starts the app with a plain `Popen` and drives it through `Session`.

| Checked | Result |
|---|---|
| Notepad++ (`-multiInst -nosession`) | tree and native menus read; Search > Find opened by `WM_COMMAND`; `type` into the text area worked |
| Notepad++ text area | a nameless UIA `pane`, Win32 class `Scintilla`, no UIA actions; its typed text then shows as the pane's name |
| Notepad++ extra windows | an "Input Indicator overlay window" pane can come first in the app's tree, so a bare `pane:nth(0)` is not safe |
| Eclipse | launcher shown, Launch, workbench on the default workspace, File > New > Project... opened and cancelled, File > Exit |
| A second worker attaching to the running Eclipse | worked: the desktop outlives the process that made it while an app is on it |
| Foreground window, sampled every 100 ms on the user's desktop | never belonged to the test app |

Not checked: the cursor position (no mouse input was used), the frozen exe, MCP servers started through the Claude or
Copilot CLI, Exploration, screenshots, a locked session.

Microsoft UFO2 has no code to reuse: picture-in-picture is in its paper only; its FAQ says "planned for future releases".
