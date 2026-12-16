# 16: Connecting to Copilot, personal or enterprise

**What to build:** One way to connect uiagent to GitHub Copilot from the command line and from Studio: a personal GitHub.com account or a company's GitHub Enterprise.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** 15 (Copilot CLI comes with uiagent)

**Status:** ready-for-agent

- [ ] `uiagent provider connect copilot` asks nothing it can learn itself, takes `--host` for an enterprise (GHE.com or Server) and `--token-file` / stdin for a token, and otherwise starts the device flow: it prints the URL and the code, as text and with `--json`, and waits until the person has approved it in a browser or a time limit ends
- [ ] An agent can run it for a person: the output says in one line what the person must do, and exit 2 names the flag that answers a missing choice
- [ ] `provider status` says connected or not, the account kind (personal or enterprise), the host and the models, without printing a token; `provider disconnect copilot` removes only uiagent's sign-in
- [ ] Studio's Settings show the same choice (personal / enterprise with host) and the same steps, through the same code
- [ ] A token never appears in a log, the run log or an error; the sanitizer test covers the new output
- [ ] Tests use a fake CLI and a fake device flow; no test signs a real account in or out
- [ ] The manual has a section CONNECT TO COPILOT with both ways and the errors an enterprise policy can give
