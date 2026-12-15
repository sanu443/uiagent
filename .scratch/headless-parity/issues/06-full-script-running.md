# 06: Full Script running from the terminal

**What to build:** The whole Operator flow without the GUI: list published Scripts, see the Parameter form, preview, run in the background or not, confirm dangerous steps, read the history, and export or import Scripts. Python Scripts can be managed and run too.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background), 02 (The engine starts itself, plus the parity test)

**Status:** ready-for-agent

- [ ] A published Script can be previewed and run by command with a Parameter file and single overrides; each step is printed as it happens
- [ ] Invalid values, dangerous steps and another open Project stop the run before anything happens, with exit 2 or 1 and the flag or field to fix
- [ ] Run history can be listed and one run shown with its steps
- [ ] Operator Parameter files can be managed by command
- [ ] A Script exported by command imports into a clean Studio folder and runs there
- [ ] Python Scripts can be listed, read, saved, run and deleted, with their Parameters
- [ ] These routes are gone from the parity test's missing list
