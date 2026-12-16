# 05: Script runs, judged by a witness

**What to build:** Tests in which one uiagent process runs a Script and a second one watches the app's tree.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [ ] Notepad++: a Script opens a new tab and types a text; the witness saw the tab, then the text
- [ ] Eclipse: a Script starts on the given workspace and creates a project; the witness saw the right workspace, the wizard and the project, in that order, and the project is on disk
- [ ] Each passes twice from a fresh start with different Parameter values
- [ ] A Script with one wrong selector, and one with a false expected value, fail at that step with exit 1 and a report that names it
- [ ] A Script that passes but does something else than the test expects is caught by the witness
- [ ] An app already open on another desktop gives exit 2 and the flags that answer
- [ ] An exported Script runs from its zip
- [ ] The user's Notepad++ settings and Eclipse workspaces are unchanged
