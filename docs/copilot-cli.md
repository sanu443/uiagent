# Copilot CLI comes with uiagent

How uiagent finds the GitHub Copilot CLI it runs for Studio's chats, sign-in and web research, the pinned copy that it
keeps in its own data folder, and the environment that program gets. Read this before changing how Copilot is started,
upgrading the pinned version, or adding a command that runs Copilot. Why it is downloaded and not embedded in the exe:
[research/copilot-cli-bundling.md](research/copilot-cli-bundling.md) (ticket 14, dated context). Connecting it to an account
(device flow, token, host, disconnect): [copilot-connect.md](copilot-connect.md). The agent-facing description is in [AGENT_MANUAL.md](../AGENT_MANUAL.md#copilot-an-llm-drives-the-app-over-mcp).

## Owner and entry points

| What | Where |
|---|---|
| Which program, its environment, the install | `uiagent/copilotcli.py`: `find()` → `Cli(path, source, version, env)`, `status()`, `install()`, `child_env()`, `PIN` |
| The CLI's license, written beside the copy | `uiagent/copilot_license.py` (`TEXT`, a string so the build needs no data file for it) |
| The command | `uiagent provider install copilot [--from ZIP]` in `uiagent/commands/provider.py` (`install`); runs in the command's own process, not in the engine |
| Callers of `find()` | `studio/providers.py` (`CopilotConversation.start`, `status`, `login`, `login_with_token`), `explore/research.py` (`cli_search`) |
| Settings | `copilot_path`, `copilot_signin` (`own` / `shared`) in `studio/store.py` `DEFAULT_SETTINGS` |

Every new place that starts Copilot CLI calls `copilotcli.find()` and runs `cli.path` with `cli.environ()` (the whole
environment, see below); never `shutil.which("copilot")` and never `{**os.environ, **cli.env}`.

## Which program runs

`find()` takes the first of:

1. `UIAGENT_COPILOT` (a path), source `UIAGENT_COPILOT`;
2. the setting `copilot_path`, source `setting`;
3. uiagent's own copy, source `uiagent`;
4. `copilot` on PATH, source `PATH`, skipping any file in a `copilot-shim` folder (VS Code's launcher, which is not the CLI).

A path given in 1 or 2 that does not exist is an error, not a reason to try the next. Nothing found: `Missing`, whose text
names `provider install copilot`, `--from` with the pinned URL, and `UIAGENT_COPILOT`. `provider status` shows the source,
path and version (`copilot --version`, kept 5 minutes while the file is the same, since every `GET /api/state` shows it; except for uiagent's copy, whose version is the pinned one); a command that needs
Copilot (a chat, `provider models`, `login`, `token`, `status --deep`) fails with that text, exit 1.

## uiagent's copy

- **Where**: `<data>\copilot\<version>\copilot.exe` and `LICENSE.md`, where `<data>` is `UIAGENT_STUDIO_DIR` when that is set,
  else `%LOCALAPPDATA%\uiagent`. Never `%TEMP%`. Next to it: `home\` (uiagent's `COPILOT_HOME`) and `cache\` (`COPILOT_CACHE_HOME`).
- **Only on request.** No command downloads it implicitly: a chat or `provider status` never waits on a 152 MB download
  that nobody asked for. `provider install copilot` downloads `PIN["url"]` (urllib, system proxy, progress on stderr);
  `--from ZIP` takes the same zip downloaded by hand. Already there and intact: nothing happens.
- **Checked twice.** The zip's SHA-256 must equal `PIN["zip_sha256"]` before anything is unpacked (else `Refused`, nothing
  kept); the exe's must equal `PIN["exe_sha256"]` before it first runs in a process (memoized per size and mtime). A changed
  exe is refused, not replaced silently; `provider install copilot` puts it back.
- **Warm-up.** `install()` starts the new copy once (`--version`): the CLI unpacks about 305 MB of itself into its cache
  on its first start, which takes about 6 s. Later starts take about 0.2 s.
- **Offline.** Once there, nothing needs the network to find or start it.
- **Signed.** `copilot.exe` 1.0.127 carries a valid Authenticode signature of "GitHub, Inc." (checked 2026-12-16), so a PC
  that only runs signed programs can allow it by publisher.

### Upgrading the pinned version

Change `PIN` in `copilotcli.py`: the version, the URL, `zip_sha256` and `zip_size` from that release's `SHA256SUMS.txt`
and asset list, and `exe_sha256` measured from `copilot.exe` in that zip. Copy `LICENSE.md` of that tag into
`copilot_license.py` if it changed. Each version has its own folder, so the old copy stays until deleted by hand.

## The environment it runs in

`child_env()` gives every Copilot CLI that uiagent starts, whatever its source:

| Variable | Value | Why |
|---|---|---|
| `COPILOT_HOME` | `<data>\copilot\home`; with `copilot_signin=shared` the user's (`COPILOT_HOME`, else `~\.copilot`) | sign-in list and settings of uiagent's own, so the user's Copilot config is never changed |
| `COPILOT_CACHE_HOME` | `<data>\copilot\cache` | the CLI unpacks itself and keeps downloaded versions there; the user's `%LOCALAPPDATA%\copilot` stays untouched and a newer version found there is not run |
| `COPILOT_AUTO_UPDATE` | `false` | the pinned version stays the one that runs |
| `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN` | left out (`TOKEN_VARS`), but the one the setting `copilot_token_env` names | they would override the sign-in made through uiagent ([copilot-connect.md](copilot-connect.md)) |

`child_env()` gives the variables added; `Cli.environ()` the whole environment: this process's without `TOKEN_VARS` (but
the chosen one), plus those.

With uiagent's own `COPILOT_HOME`, a PC where the user signed in to their own Copilot CLI starts as "signed out" for
uiagent: connect it through uiagent (`provider connect copilot`), or share the user's sign-in
with `uiagent settings set copilot_signin=shared`. The OAuth token itself lives in the Windows credential store, which
every `COPILOT_HOME` shares (research §3).

## Measured (2026-12-16, v1.0.127, this PC)

| What | Value |
|---|---|
| `uiagent.exe` | unchanged by this (the CLI is not inside it) |
| Download, `copilot-win32-x64.zip` | 152,321,131 bytes, 23 s from github.com |
| `copilot.exe` unpacked | 212,302,616 bytes |
| Its cache after the first start | about 305 MB |
| `provider install copilot --from ZIP` | 9.3 s in all (hashing, unpacking, first start 6.2 s) |
| A later start (`--version`) | 0.2 s |

## Checks

- `tests/unit/test_copilot_cli.py`: the order, VS Code's launcher skipped, the zip and exe checksums, a failed download,
  the missing case, the folders and environment (fake zip and fake CLI; nothing downloaded).
- `tests/unit/test_command_provider.py`: `provider status` naming source and version, the missing case at the commands
  (exit 0 for `status`, 1 for the others), `provider install --from`.
- `tests/integration/test_exe_copilot.py` (`UIAGENT_EXE`; `UIAGENT_COPILOT_ZIP` for the real zip): the built exe from a
  clean data folder with an empty PATH.
