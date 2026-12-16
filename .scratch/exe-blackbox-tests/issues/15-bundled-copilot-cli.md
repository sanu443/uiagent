# 15: Copilot CLI comes with uiagent

**What to build:** uiagent finds or provides the Copilot CLI by itself, in the way ticket 14 recommends, so a new PC needs no install.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** 14 (Research: shipping GitHub Copilot CLI inside uiagent)

**Status:** ready-for-agent

- [ ] Order of use: a path given in settings or `UIAGENT_COPILOT`, then the copy that comes with uiagent, then `copilot` on PATH; `provider status --json` names which one and its version
- [ ] The copy is kept in uiagent's data folder, checked against a known checksum before it runs, never in `%TEMP%`, and a run without network uses the copy already there
- [ ] It never changes the user's own Copilot install or its config; uiagent's copy has its own config folder unless the user chooses to share the sign-in
- [ ] Without network and without a copy, the commands that need Copilot say exactly what is missing and how to fix it, and exit 1
- [ ] The release size and the time of the first start are measured and written in the release guide
- [ ] Unit tests with a fake CLI cover the order, the checksum and the missing case; a black-box test checks `provider status` from a clean data folder
- [ ] The manual's Copilot section describes it
