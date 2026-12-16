# 14: Research: shipping GitHub Copilot CLI inside uiagent

**What to build:** A research note, no product code: how uiagent can carry GitHub Copilot CLI so that a new PC needs no separate install, and how a person signs in to GitHub.com or to a GitHub Enterprise (Copilot Business/Enterprise, GHE.com data residency, GHE Server).

Type: research

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] Which official forms of Copilot CLI exist for Windows x64 (standalone binary, npm package needing Node, winget), with version, size and download URL, from primary sources (GitHub docs, the CLI's repository and releases)
- [x] What GitHub's license and terms allow: shipping the binary inside another exe, or only downloading it from GitHub on first use. Quote the clause. If unclear, say so; ticket 15 then downloads instead of embedding
- [x] Every sign-in way the CLI supports without its interactive TUI (device flow, `login --with-token`, `--host`, `COPILOT_GH_HOST`, tokens in the environment), which work for personal, enterprise-managed (EMU) and GHE.com accounts, and where the CLI stores the result
- [x] How the CLI's own updates and its config folder (`COPILOT_HOME`) behave when started by another program, and how to keep the user's own install and config untouched
- [x] What a corporate PC may block (download of an exe, running from `%TEMP%`, proxies) and how the CLI is told about a proxy
- [x] The note is `docs/research/copilot-cli-bundling.md` with sources and dates, linked from the release guide; ticket 15 and 16 get a recommendation each

## Comments

2026-12-16, research agent: done in [docs/research/copilot-cli-bundling.md](../../../docs/research/copilot-cli-bundling.md), with sources
and dates. Ticket 15: download the pinned `copilot-win32-x64.zip` from GitHub on first use (hash pinned in uiagent's code, `--from <zip>`
offline), unpack to uiagent's own folder, run with its own `COPILOT_HOME` and `COPILOT_CACHE_HOME` and `COPILOT_AUTO_UPDATE=false`; the
license allows embedding, but a 212 MB exe inside a one-file 16 MB exe that unpacks to `%TEMP%` on every start is the wrong trade. Ticket 16:
device flow (`login --device-code [--host]`) and token on stdin (`login --with-token [--host]`) for personal, EMU and GHE.com; GHE Server
users connect their GitHub.com or GHE.com account. Not verified (would need a sign-in or a 152 MB download): the device flow's output text,
whether `copilot.exe` is Authenticode-signed, and whether the Windows credential store is shared between `COPILOT_HOME`s.
