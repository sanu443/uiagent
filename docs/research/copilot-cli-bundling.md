# Research: shipping GitHub Copilot CLI with uiagent, and signing it in

Research note for ticket 14 of `exe-blackbox-tests` (2026-12-16). It answers how uiagent can carry Copilot CLI so that a new PC
needs no separate install, and how a person connects a personal or company account. It is dated context, not a contract: the
code and [release.md](../release.md) own what is built. Sources are listed at the end, each with the date it was read; facts
marked *(CLI help)* come from the installed CLI 1.0.128-2's own help, read without signing in; *(inferred)* means not verified.

## Recommendations

**Ticket 15 (Copilot inside): download on first use, from GitHub, pinned and checked. Do not embed it in `uiagent.exe`.**

- The license allows embedding (below), but the Windows x64 CLI is one `copilot.exe` of 212 MB (152 MB zipped). `uiagent.exe` is a
  PyInstaller one-file exe of about 16 MB that unpacks itself into `%TEMP%` on every start ([release.md](../release.md)): embedding
  would make every download 10 times larger, every start unpack 212 MB, and run Copilot from `%TEMP%`. The work PC would also
  download it again with every uiagent release.
- Pin one version in uiagent's code: the URL
  `https://github.com/github/copilot-cli/releases/download/v<version>/copilot-win32-x64.zip` and its SHA-256 (copied from that
  release's `SHA256SUMS.txt` into uiagent's source, so a changed file is refused). Unpack to a folder of uiagent's own, for example
  `%LOCALAPPDATA%\uiagent\copilot\<version>\copilot.exe`, never `%TEMP%`. Ship the CLI's `LICENSE.md` next to it.
- Start it always with `COPILOT_HOME` and `COPILOT_CACHE_HOME` set to uiagent's own folders and `COPILOT_AUTO_UPDATE=false`
  (plus `--no-auto-update`). Without the cache variable, the CLI reads and writes `%LOCALAPPDATA%\copilot`, the user's cache,
  and may run a newer CLI version found there instead of the pinned one.
- Offline or blocked download: a command that takes the zip from a file (`--from <zip>`), checked against the same hash. If neither
  works, a `copilot` on PATH may be used as a fallback, still with uiagent's `COPILOT_HOME`, so the user's config stays untouched.
- Optional later: attaching the zip to uiagent's own release is allowed only "as part of" uiagent; a loose asset next to the exe
  is close to "on a standalone basis" (§2 below). Not needed if the download from GitHub works.

**Ticket 16 (connect to Copilot): two ways, run through the pinned CLI with uiagent's `COPILOT_HOME`.**

| Account | Device flow | Token |
|---|---|---|
| Personal (GitHub.com: Free, Pro, Pro+) | `copilot login --device-code` | fine-grained PAT, owner = the person, permission "Copilot Requests" |
| Company on GitHub.com (Business/Enterprise, also EMU) | the same; EMU signs in through the company's SSO page in the browser | the same, if the enterprise allows fine-grained PATs *(inferred)* |
| GHE.com (data residency) | `copilot login --device-code --host https://<sub>.ghe.com` | PAT made on `<sub>.ghe.com`, with `--host` |
| GHE Server | not a sign-in target: the Copilot seat lives on GitHub.com or GHE.com, so connect that account as above | — |

- Device flow is the default ticket 16 should offer: an agent can start it, read the code and URL from the CLI's output and tell
  the person. Force it with `--device-code`, since on a desktop the CLI's default is the browser flow. The exact output text was
  not seen (that would mean signing in): parse it loosely and show it whole if parsing fails.
- Token: pass it on stdin to `copilot login --with-token [--host H]`, never on the command line. Classic `ghp_` tokens are refused.
- Not offered by uiagent: EMU's "Microsoft Entra" option (only in the interactive `/login`, public preview); GHE Server's
  air-gapped mode (admin-configured model provider, environment variables only, GHES 3.22.3+, and the variables are not in
  1.0.128's help). A later ticket can pass those environment variables through if a user needs it.
- Signing out: the CLI has no `logout` command, only `/logout` in its interactive mode. With uiagent's own `COPILOT_HOME`, signing
  out of uiagent can mean removing the account from that folder *(inferred; the token in Windows Credential Manager, see below,
  stays unless removed too)*.

## 1. Official forms for Windows x64

Latest stable on 2026-12-16: **v1.0.127**, published 2026-12-15 (the installed CLI here is the prerelease 1.0.128-2).

| Form | How | Size (v1.0.127) | Needs |
|---|---|---|---|
| Standalone zip | `https://github.com/github/copilot-cli/releases/download/v1.0.127/copilot-win32-x64.zip`; holds only `copilot.exe` | 152,321,131 bytes zipped, `copilot.exe` 212,302,616 | nothing |
| npm tarball / package | `npm install -g @github/copilot`; the platform part `@github/copilot-win32-x64` holds `copilot.exe` (212 MB unpacked); also `github-copilot-1.0.127-win32-x64.tgz` in the release | 117,278,412 bytes | Node.js 22+ |
| WinGet | `winget install GitHub.Copilot` (`GitHub.Copilot.Prerelease`) | — | winget |
| ARM64 | `copilot-win32-arm64.zip` | 155,332,741 | — |

- Each release has `SHA256SUMS.txt`; for v1.0.127, `copilot-win32-x64.zip` is
  `f69c2f743bb9ae99e8b7b6fc6af4d756c0067c96160119264fe4b037598e9355`.
- Release downloads redirect from `github.com` to `release-assets.githubusercontent.com`; a firewall must allow both.
- The install script (`gh.io/copilot-install`) is for macOS and Linux only.
- The `copilot` on this PC is VS Code's launcher (`...\Microsoft VS Code\bin\copilot-shim\copilot.exe`, 748 KB), not the CLI
  itself. `shutil.which("copilot")` (today's `exe()` in `uiagent/studio/providers.py`) finds such launchers too.
- Whether `copilot.exe` is Authenticode-signed was not checked (it means downloading 152 MB). Ticket 15 should check it, since
  some corporate PCs only run signed programs.

## 2. What the license allows

The CLI has its own license, `LICENSE.md` in `github/copilot-cli` (GitHub reports it as "Other"; last changed 2026-09-09):

> 1. License Grant — "[...] GitHub also grants you the right to reproduce and redistribute unmodified copies of the Software as part
> of an application or service."
>
> 2. Redistribution Rights and Conditions — "You may reproduce and redistribute the Software only in accordance with all of the
> following conditions: The Software is distributed only in unmodified form; The Software is redistributed solely as part of an
> application or service that provides material functionality beyond the Software itself; The Software is not distributed on a
> standalone basis or as a primary product; You include a copy of this License and retain all applicable copyright, trademark, and
> attribution notices; and Your application or service is licensed independently of the Software."

- So embedding the unmodified exe in uiagent, or uiagent downloading it, is allowed, with `LICENSE.md` shipped alongside.
  Not allowed: changing it (§3 "Modify, adapt [...]") or using GitHub's logos beyond naming it.
- §8: the services it reaches are under their own terms; every user needs their own Copilot access. Bundling the CLI gives
  nobody a Copilot seat.
- For organizations: if an owner or enterprise administrator has turned Copilot CLI off, members cannot use it (install docs).

## 3. Sign-in ways without the interactive TUI

From `copilot login --help` *(CLI help)* and the authentication docs:

- `copilot login`: browser flow on a local desktop (loopback callback), device code flow in remote/CI/no-display
  environments; `--device-code` / `--web-flow` force one.
- `copilot login --with-token`: reads the token from stdin.
- `--host <url>`: for GHE.com (`https://<sub>.ghe.com`); otherwise `COPILOT_GH_HOST`, then `GH_HOST`, then `https://github.com`.
  `COPILOT_GH_HOST` exists so Copilot can target github.com or GHE.com while `GH_HOST` points at a GHE Server for `gh`.
- Environment tokens, in order, over any stored one: `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN`; then the stored OAuth
  token; then `gh auth token` as the last fallback. So a `GH_TOKEN` in the user's environment silently overrides what uiagent
  connected: ticket 16 should clear these for the child process unless uiagent set them.
- Token types: OAuth (`gho_`), fine-grained PAT (`github_pat_`, owner = personal account, "Copilot Requests"), GitHub App
  user-to-server (`ghu_`, environment only). Classic PAT (`ghp_`): not supported.
- EMU: browser/device flow on github.com; "Microsoft Entra" sign-in only through interactive `/login`, Windows and macOS, CLI
  1.0.113+, public preview, needs an Entra tenant connected by OIDC.
- GHE Server: Copilot is licensed on GitHub.com or GHE.com; "Users will then be able to authenticate to their cloud account to
  use Copilot in local clients such as Copilot CLI". The air-gapped mode (GHES 3.22.3+) uses `COPILOT_OFFLINE=true`,
  `COPILOT_PROVIDER_GHES_HOST`, `COPILOT_PROVIDER_GHES_TOKEN` (a GHES PAT, preferably from `gh auth token --hostname`), no Copilot
  license, an admin-configured model provider, and no GitHub-hosted models, MCP server, web tools or auto-update.

**Where the result goes:** the OAuth token in the OS credential store under the service name `copilot-cli` (Windows Credential
Manager); the account list (`loggedInUsers`, `lastLoggedInUser`) in `$COPILOT_HOME/config.json`. Without a usable credential store
the CLI asks before writing the token in plain text to `config.json`, and without a terminal it does not save it and exits 1;
setting `storeTokenPlaintext` writes it there directly *(CLI help)*. The credential store is shared by every `COPILOT_HOME`
*(inferred)*: signing in through uiagent may add or replace an entry the user's own CLI also sees for the same account and host.
Ticket 16 should either accept that (same account, same token) or store the token itself and hand it over as
`COPILOT_GITHUB_TOKEN` to the child only.

## 4. Updates and the config folder when another program starts it

*(CLI help: `copilot help environment`, `help config`, `update --help`)*

- Auto-update is on by default: it downloads newer versions into the cache and "a downloaded version applies at your next
  launch". `--no-auto-update` or `COPILOT_AUTO_UPDATE=false` turn it off, and then "launches ignore any newer version already in the
  package cache and run the version built into the installed binary". `COPILOT_AUTO_UPDATE=false` also stops plugin updates.
- `COPILOT_HOME` (default `~/.copilot`) holds `settings.json`, `config.json` (accounts, trusted folders), `mcp-config.json`,
  instructions, agents, skills, hooks, plugins, `session-state/`, `logs/`.
- `COPILOT_CACHE_HOME` (default `%LOCALAPPDATA%\copilot`) holds downloaded CLI versions and other caches and is **not** affected by
  `COPILOT_HOME`. On this PC it is in use by the user's own CLI.
- The CLI also reads instructions from the working folder (`AGENTS.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, ...)
  and `COPILOT_CUSTOM_INSTRUCTIONS_DIRS`; uiagent's working folder for the provider decides what it picks up.
- So: own `COPILOT_HOME`, own `COPILOT_CACHE_HOME`, `COPILOT_AUTO_UPDATE=false`, and the user's `~/.copilot`,
  `%LOCALAPPDATA%\copilot` and their own `copilot` stay untouched (apart from the credential store, §3).

## 5. What a corporate PC may block, and proxies

- Downloading an exe: the zip comes from `github.com` and `release-assets.githubusercontent.com`. Hence `--from <zip>` for PCs
  where only a browser download works. The work PC already downloads `uiagent.exe` from GitHub releases
  ([release.md](../release.md)), so the same hosts probably work there *(inferred)*.
- Running programs from `%TEMP%` or user folders (AppLocker, WDAC, SmartScreen): `uiagent.exe` itself already runs from a user
  folder and unpacks into `%TEMP%` on the work PC, so a user folder under `%LOCALAPPDATA%` is the least new risk *(inferred)*;
  an unsigned exe may still be blocked where `uiagent.exe` is allowed by path or hash only.
- Network to Copilot: `github.com/login/*`, `api.github.com/copilot_internal/*`, `*.githubcopilot.com` (plan endpoints
  `*.individual|business|enterprise.githubcopilot.com`), telemetry hosts; for GHE.com `<sub>.ghe.com` and `*.<sub>.ghe.com`. The
  allowlist reference lists no CLI-specific hosts besides voice features.
- Proxy *(CLI help)*: the CLI uses the Windows system proxy, including PAC scripts (`COPILOT_SYSTEM_PROXY=0` turns that off,
  `COPILOT_PAC_EVALUATION_TIMEOUT_MS`), Kerberos/Negotiate proxy authentication by default (`COPILOT_PROXY_KERBEROS`,
  `proxyKerberosServicePrincipal`), `HTTP_PROXY`/`HTTPS_PROXY`/`NO_PROXY` from the environment, or the `proxyUrl` setting in
  `settings.json` (environment wins). uiagent only needs to pass its environment on; a `proxyUrl` in the user's own
  `~/.copilot/settings.json` is not read once `COPILOT_HOME` is uiagent's, so a proxy that only lives there must be set again.

## Sources

All read on 2026-12-16.

- `github/copilot-cli` repository: [README.md](https://github.com/github/copilot-cli/blob/main/README.md) (installation forms,
  PAT), [LICENSE.md](https://github.com/github/copilot-cli/blob/main/LICENSE.md) (commit of 2026-09-09),
  [release v1.0.127](https://github.com/github/copilot-cli/releases/tag/v1.0.127) (assets, sizes, `SHA256SUMS.txt`, read with
  `gh release view`; the zip's file list read from its central directory).
- npm registry: [`@github/copilot`](https://www.npmjs.com/package/@github/copilot) 1.0.127 and `@github/copilot-win32-x64` 1.0.127
  (`dist.unpackedSize`, `bin`).
- GitHub Docs: [Installing GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/install-copilot-cli),
  [Authenticating GitHub Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/set-up-copilot-cli/authenticate-copilot-cli),
  [About GitHub Copilot CLI](https://docs.github.com/en/copilot/concepts/agents/about-copilot-cli),
  [Copilot allowlist reference](https://docs.github.com/en/copilot/reference/copilot-allowlist-reference),
  [About GitHub Copilot on GitHub Enterprise Server (3.22)](https://docs.github.com/en/enterprise-server@3.22/copilot/copilot-on-ghes/about-copilot-on-ghes),
  [Set up Copilot CLI for GHES (3.22)](https://docs.github.com/en/enterprise-server@3.22/copilot/copilot-on-ghes/set-up-copilot-cli).
  The pages show no date of their own.
- Installed CLI `GitHub Copilot CLI 1.0.128-2` (through VS Code's launcher): `copilot --version`, `--help`, `login --help`,
  `update --help`, `help environment`, `help config`. Nothing was signed in or out and no chat was started.
