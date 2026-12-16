# 16: Connecting to Copilot, personal or enterprise

**What to build:** One way to connect uiagent to GitHub Copilot from the command line and from Studio: a personal GitHub.com account or a company's GitHub Enterprise.

Shared decisions: [spec](../spec.md), in particular its amendment of 2026-12-16 (afternoon).

**Blocked by:** 15 (Copilot CLI comes with uiagent)

**Status:** ready-for-agent

- [x] `uiagent provider connect copilot` asks nothing it can learn itself, takes `--host` for an enterprise (GHE.com or Server) and `--token-file` / stdin for a token, and otherwise starts the device flow: it prints the URL and the code, as text and with `--json`, and waits until the person has approved it in a browser or a time limit ends
- [x] An agent can run it for a person: the output says in one line what the person must do, and exit 2 names the flag that answers a missing choice
- [x] `provider status` says connected or not, the account kind (personal or enterprise), the host and the models, without printing a token; `provider disconnect copilot` removes only uiagent's sign-in
- [x] Studio's Settings show the same choice (personal / enterprise with host) and the same steps, through the same code
- [x] A token never appears in a log, the run log or an error; the sanitizer test covers the new output
- [x] Tests use a fake CLI and a fake device flow; no test signs a real account in or out
- [x] The manual has a section CONNECT TO COPILOT with both ways and the errors an enterprise policy can give

## Comments

**2026-12-16, implementation (branch `exe-blackbox-tests-16`).** Built on ticket 15's `copilotcli.find()` and ticket 14's
recommendation. Guide: `docs/copilot-connect.md`; code: `uiagent/studio/connect.py`, routes in `server.py` (`_copilot`),
commands `provider connect|disconnect copilot`; manual section CONNECT TO COPILOT.

Decisions (no user available):
- **The device flow runs in the engine**, not in the command (`server.copilot_flow`, one at a time), so the page and the
  command share it: `connect --no-wait` prints URL and code and returns; running `connect` again joins the same flow and waits.
  The flow ends after 900 s (GitHub's device-code life). A flow approved while nobody waited is reported to the next `connect`
  instead of "already connected" (found by the exe's black-box test; unit test added).
- **Kind comes from the host only**: none/github.com = `personal` (also company seats and EMU there), `*.ghe.com` =
  `enterprise`. Any other host is taken for GHE Server and refused with the advice (exit 1).
- **Missing choice -> exit 2**: only "already connected" (`--again`). Nothing else is asked: the host is the saved one.
- **Token**: `--token-file FILE` (`-` = stdin; UTF-8/UTF-16 with BOM as PowerShell writes) and `--use-env NAME`. Stdin is
  not read without `--token-file -`, so an agent's empty stdin never blocks. `ghp_` refused before the CLI runs.
- **Environment tokens**: `Cli.environ()` drops `COPILOT_GITHUB_TOKEN`, `GH_TOKEN`, `GITHUB_TOKEN` for every Copilot uiagent
  starts (chats, status, login, research), but the one in the new setting `copilot_token_env` (`--use-env`). Every caller
  now passes the whole environment (`_Proc(..., whole=True)`, `start_console(args, env)`, `research._run`).
- **Disconnect** removes the accounts from uiagent's own `COPILOT_HOME\config.json` only, never the credential store (the
  person's own CLI may share the entry); refused with `copilot_signin=shared`. `provider logout copilot` stays exit 1 and
  points to it.
- **Models**: `connect` proves the sign-in with an ACP session (no prompt) and lists the models; `status --deep` too
  (`model_ids`); plain `status` does not open a session.
- **Policy errors**: `connect.explain` adds what to do for loosely matched messages (policy off, no seat, SAML, IP allow list,
  fine-grained tokens restricted, bad credentials). The real wording was not all seen.
- **Studio**: the Copilot card has Install (when missing; `POST .../install`, a parity exception because the command runs the
  same `copilotcli.install` in its own process), personal/enterprise choice with host, Connect with the code on the page,
  token box, Test connection, Disconnect. Checked in headless Edge against the fake CLI (a flow started by a command shows
  on opening; Connect for `acme.ghe.com` showed the code and then "connected", 2 models).
- The sanitizer check sits in `test_command_connect.py` (`test_the_new_output_passes_the_sanitizer`): the new output with a
  token in the environment and a refused token has no secret, and `leaks()` finds nothing.

Not verified (needs a real sign-in, which no agent may do): the real CLI's device-flow output (parsed by pattern; unparsed
output is passed on), whether `copilot login --device-code` prints it when its output is a pipe, and that removing the
account from `config.json` signs uiagent's Copilot out. Recorded in ASSUMPTIONS A13 and the guide. The first real connect
should check them.
