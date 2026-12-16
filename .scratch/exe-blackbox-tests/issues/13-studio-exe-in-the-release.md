# 13: The Studio exe in the release

**What to build:** A second exe, `uiagent-studio.exe`, built from the same commit: Studio's window with no console. The release carries both; the work PC downloads only `uiagent.exe`.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `build-exe.ps1` builds both exes from one commit in one run; both print the same `--version`, which says which one it is
- [ ] Started with no arguments, `uiagent-studio.exe` opens Studio with no console window; `uiagent.exe` keeps every command and stays the one the manual describes
- [ ] Both share the same data folder and engine: Studio opened from one sees the apps, Scripts and conversations made with the other
- [ ] `publish-release.ps1` stages and checksums both; `SHA256SUMS.txt` lists both
- [ ] The manual's GET IT section says the work PC downloads `uiagent.exe`, the manual and the tests only, and what the Studio exe is for
- [ ] The release guide lists every asset with its purpose and size
