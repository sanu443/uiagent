# 15: Copilot CLI comes with uiagent

**What to build:** uiagent finds or provides the Copilot CLI by itself, in the way ticket 14 recommends, so a new PC needs no install.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** 14 (Research: shipping GitHub Copilot CLI inside uiagent)

**Status:** ready-for-agent

- [x] Order of use: a path given in settings or `UIAGENT_COPILOT`, then the copy that comes with uiagent, then `copilot` on PATH; `provider status --json` names which one and its version
- [x] The copy is kept in uiagent's data folder, checked against a known checksum before it runs, never in `%TEMP%`, and a run without network uses the copy already there
- [x] It never changes the user's own Copilot install or its config; uiagent's copy has its own config folder unless the user chooses to share the sign-in
- [x] Without network and without a copy, the commands that need Copilot say exactly what is missing and how to fix it, and exit 1
- [x] The release size and the time of the first start are measured and written in the release guide
- [x] Unit tests with a fake CLI cover the order, the checksum and the missing case; a black-box test checks `provider status` from a clean data folder
- [x] The manual's Copilot section describes it

## Comments

**2026-12-16, implementation (branch `exe-blackbox-tests-15`).** Built as ticket 14 recommends and the orchestrator accepted.
Guide: `docs/copilot-cli.md`; code: `uiagent/copilotcli.py`.

Decisions (no user available):
- **No implicit download.** Only `uiagent provider install copilot [--from ZIP]` puts the copy there (progress on stderr, also
  with `--json`). A command that needs Copilot and finds none fails at once, exit 1, with the text "Copilot CLI is not here ..."
  naming `provider install copilot`, `--from` with the pinned URL, and `UIAGENT_COPILOT`; `provider status` says the same with
  exit 0. Reason: an agent on a corporate PC must never wait silently on 152 MB, and a chat turn in the engine has no way to show
  progress. `install` runs in the command's own process, not in the engine.
- **Pinned v1.0.127**: zip SHA-256 `f69c2f74...` (from `SHA256SUMS.txt`, matched by the real download here) and the exe's SHA-256
  `9540b66d...` (measured from that zip), both in `copilotcli.PIN`. The zip is checked before unpacking, the exe before its
  first run in each process (memoized by size + mtime). A changed exe is refused, not silently replaced or skipped for PATH.
- **Folder**: `<UIAGENT_STUDIO_DIR>\copilot\` when that variable is set, else `%LOCALAPPDATA%\uiagent\copilot\`; in it
  `<version>\copilot.exe` + `LICENSE.md`, `home\` (COPILOT_HOME), `cache\` (COPILOT_CACHE_HOME). The license text is a Python
  string (`uiagent/copilot_license.py`) so `build-exe.ps1` needs no change (ticket 13 edits it in parallel).
- **Order**: `UIAGENT_COPILOT`, setting `copilot_path`, uiagent's copy, PATH (files in a `copilot-shim` folder skipped). A path
  given in the variable or the setting that does not exist is an error, not a fallback.
- **Config**: every Copilot uiagent starts, from any source, gets uiagent's COPILOT_HOME and COPILOT_CACHE_HOME and
  COPILOT_AUTO_UPDATE=false (no `--no-auto-update` flag: the variable covers it and works with `login` too). Setting
  `copilot_signin=shared` uses the person's own COPILOT_HOME (else `~\.copilot`); the cache stays uiagent's.
- **Consequence**: on a PC where the person signed in to their own `copilot`, uiagent now starts signed out until it is
  signed in through uiagent or `settings set copilot_signin=shared`. Written in the manual.
- `copilot.exe` 1.0.127 is Authenticode-signed by "GitHub, Inc." (valid, checked here).
- The black-box test is `tests/integration/test_exe_copilot.py` (`UIAGENT_EXE`; `UIAGENT_COPILOT_ZIP` for the real zip), because
  the suite of ticket 04 does not exist yet; it imports nothing from uiagent and should move into that suite's Studio group.

Measured (this PC): download 23 s; `install --from` 9.3 s in all, of which the first start 6.2 s (the CLI unpacks about 305 MB
into its cache); later starts 0.2 s; `uiagent.exe` unchanged (16.9 MB). In `docs/release.md` and `docs/copilot-cli.md`.

For ticket 16: `copilotcli.find()` returns `Cli(path, source, version, env)`; run `[cli.path, ...]` with
`{**os.environ, **cli.env}` (raises `Missing` / `Refused`, both RuntimeError, with the fix in the text). `providers.login`,
`login_with_token` and `start_console(args, env)` already use it. The sign-in lands in uiagent's own COPILOT_HOME
(`cli.env["COPILOT_HOME"]`); the research's point about `GH_TOKEN` / `GITHUB_TOKEN` overriding it is not handled yet. Studio's
Settings page shows `detail` when Copilot is missing but has no Install button.

