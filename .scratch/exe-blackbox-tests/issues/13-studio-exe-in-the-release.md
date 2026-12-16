# 13: The Studio exe in the release

**What to build:** A second exe, `uiagent-studio.exe`, built from the same commit: Studio's window with no console. The release carries both; the work PC downloads only `uiagent.exe`.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] `build-exe.ps1` builds both exes from one commit in one run; both print the same `--version`, which says which one it is
- [x] Started with no arguments, `uiagent-studio.exe` opens Studio with no console window; `uiagent.exe` keeps every command and stays the one the manual describes
- [x] Both share the same data folder and engine: Studio opened from one sees the apps, Scripts and conversations made with the other
- [x] `publish-release.ps1` stages and checksums both; `SHA256SUMS.txt` lists both
- [x] The manual's GET IT section says the work PC downloads `uiagent.exe`, the manual and the tests only, and what the Studio exe is for
- [x] The release guide lists every asset with its purpose and size

## Comments

Built on branch `exe-blackbox-tests-13`. Guide: `docs/release.md`, "The two exes" and "What is in a release".

Decisions (no user available):
- **Two PyInstaller runs in one `build-exe.ps1` run**, same source and one `_buildinfo.py`, not a shared spec file: simplest, and
  the second run reuses the first's cache (about 40 s more). The Studio exe has its own entry script that sets `frozen.STUDIO_EXE`
  before anything else; `frozen.kind()` gives `source` / `exe` / `studio exe`, and `--version` differs only in that word.
- **Children of the Studio exe run as the Studio exe** (`frozen.self_command` unchanged). A PyInstaller `--windowed` exe has working
  standard streams when its parent gives it pipes (checked: `--version` piped, `mcp` over stdio); with none (double-click)
  `frozen.windowed_stdio` points them at the null device so a print never fails.
- **The Studio exe's engine ends by itself** (`engine.end_when_unused`): with no console nobody could stop it. It ends 30 s after its
  last Studio window closed while busy with nothing, or 5 minutes after start if no window ever came. Only for a person's Studio
  (`not --auto`); a command's engine behaves as before.
- `uiagent.exe` with no arguments still opens Studio (with its console), as before; the manual keeps describing `uiagent.exe` only.
- **`publish-release.ps1 -StageOnly`** stops after staging `.release\` and lists the files with sizes; it implies `-AllowUnpushed`.
  Step 4 has a marked place where ticket 11 adds `uiagent-tests.zip` (ticket 12's script) to `$assets`.

What was seen:
- `.\publish-release.ps1 -StageOnly -SkipTests`: both exes built in one run, both `--version` lines equal but `exe` / `studio exe`
  (the script checks it), `.release\` held `uiagent.exe` 16.1 MB, `uiagent-studio.exe` 16.1 MB, `AGENT_MANUAL.md` 0.1 MB,
  `SHA256SUMS.txt` listing all three.
- `tests/integration/test_studio_exe.py` with `UIAGENT_EXE=dist\uiagent.exe`: 4 passed (one build; PE subsystem 2 vs 3; an app and a
  Script made by `uiagent.exe` seen through an engine the Studio exe started, `uiagent.exe` commands served by that engine, and back;
  `uiagent-studio.exe mcp` answers `initialize` over stdio).
- By hand: `uiagent-studio.exe` started with no arguments on its own data folder and port: no console (no conhost child), the engine
  says `started by a user ... (studio exe ...)`, and it started `msedge.exe --app=http://127.0.0.1:<port>/`. On this PC that Edge
  showed only Edge's own dialog "an existing instance is running with elevated privileges" (the user's Edge runs elevated), so the
  page itself was not seen; `uiagent.exe` with no arguments opens the same way. A page stream held and closed by hand: the engine
  ended 30 s later and both processes of the exe were gone.
- After the merge of `exe-blackbox-tests` (52e0031): unit suite 863 passed; rebuilt, `test_studio_exe.py` 4 passed. A build that
  stopped halfway once left an old Studio exe beside a new `uiagent.exe`, and the version test caught it; `build-exe.ps1` now
  deletes both exes before building (that line was only parsed, not run in a full build).
- Not done: a published release (not allowed here); the page rendered in an app window on a PC without an elevated Edge.
