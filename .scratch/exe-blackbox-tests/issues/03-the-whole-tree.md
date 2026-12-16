# 03: The whole tree, and watching it

**What to build:** A read-only command that prints an app's complete accessibility tree as JSON, and with `--watch` a timed line for each change.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01 (One baseline)

**Status:** ready-for-agent

- [ ] Every captured element appears once, in order, with the fields the spec names; nothing is shortened, merged, guessed or limited
- [ ] A minimized window's elements keep the off-screen state UIA reports
- [ ] The value of a password field never appears, and the element says it was left out
- [ ] `--watch` prints the first tree and then one line per change, survives a moment in which the tree can't be read, and ends when the app closes, after a given time, or when it is stopped
- [ ] It works with `--background` while another uiagent process runs a Script on the same app
- [ ] The time of one read on Notepad++ and Eclipse is measured and written in the limitations guide
- [ ] Works from the built exe; the manual has the command, its fields and an example
