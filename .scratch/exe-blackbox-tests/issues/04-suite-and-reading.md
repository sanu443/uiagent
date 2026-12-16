# 04: The suite, with the reading commands

**What to build:** The black-box suite with its first group: looking at an app with `windows`, `snapshot`, `find`, `describe`, `menu` and the tree command.

Shared decisions: [spec](../spec.md).

**Blocked by:** 03 (The whole tree, and watching it)

**Status:** ready-for-agent

- [ ] One command runs the suite on the built exe, and one option picks a group
- [ ] No test file imports uiagent, and a test fails if one does
- [ ] Each test has its own folder, data, port and hidden desktop, with no Python or repo reachable for the exe
- [ ] A missing exe, or one not built from the current commit, fails the run and says what to do
- [ ] The reading commands are checked on the demo app and Notepad++, including no matching window and a wrong selector, with their exit codes
- [ ] Afterwards no app, engine or session that the suite started is left, also after a failed or stopped run, and nothing else was closed
- [ ] On a failure the run log and the trees are kept and their folder is printed
- [ ] The test guide says how to run it and how to add a test
