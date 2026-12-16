# Connecting Copilot to an account

How uiagent's Copilot CLI is connected to a personal or company GitHub account: the device flow and its parsing, the token
way, the tokens in the environment, the host and kind, disconnecting, and the Settings card in Studio that uses the same code.
Read this before changing `provider connect|disconnect|status copilot`, the Copilot card of Studio's Settings, or what
uiagent passes to Copilot about accounts. Which program runs and its environment: [copilot-cli.md](copilot-cli.md). Why the
device flow and a fine-grained token: [research/copilot-cli-bundling.md](research/copilot-cli-bundling.md) (§3, dated). The
agent-facing description is the manual's CONNECT TO COPILOT ([AGENT_MANUAL.md](../AGENT_MANUAL.md#connect-to-copilot)).

## Owner and entry points

| What | Where |
|---|---|
| Host and kind, the token check, the device flow, policy errors explained, disconnect | `uiagent/studio/connect.py`: `host_of`, `kind`, `check_token`, `DeviceFlow`, `do_line`, `explain` (`POLICY`), `account`, `disconnect` |
| The engine's routes | `uiagent/studio/server.py` `Handler._copilot`: `POST/GET /api/providers/copilot/connect`, `.../connect/cancel`, `.../disconnect`, `.../install`; the token route checks the host too |
| Status: connected, account, kind, host, token variables, models (`--deep`) | `uiagent/studio/providers.py` `status` |
| Token sign-in (classic tokens refused, secrets hidden in errors) | `providers.login_with_token` |
| Tokens left out of Copilot's environment | `uiagent/copilotcli.py`: `TOKEN_VARS`, `Cli.environ()`, `env_tokens`, `token_env` (setting `copilot_token_env`) |
| The commands | `uiagent/commands/provider.py`: `connect`, `disconnect`; `status` shows the kind and models |
| The page | `uiagent/studio/static/app.js`: `openSettings` (the Copilot card), `flowBox`, `followFlow` |

The command and the page call the same routes, so they run the same code. The flow lives in the engine
(`server.copilot_flow`, one at a time), not in the command: a command can stop and be run again, and the page shows a flow
that a command started.

## Host and kind

`host_of` decides from what is given (`--host`, the page's field, else the saved setting `copilot_host`): nothing,
`github.com` → None (github.com, kind `personal`: a personal account or a company seat there, also EMU); `*.ghe.com` →
`https://ORG.ghe.com` (kind `enterprise`); any other host name is taken for GitHub Enterprise Server and refused with the
advice to connect the github.com or GHE.com account that holds the seat (GHES's air-gapped mode is out of scope). The kind is
known only from the host: a company seat on github.com reads `personal`.

## The device flow

`DeviceFlow.start` runs `copilot login --device-code [--host H]` with `Cli.environ()` (plus `COPILOT_GH_HOST`), stdin closed,
no window, and reads its output on a thread. States: `starting` → `waiting` (URL and code found) → `connected` (exit 0),
`failed` (another exit; the last line, passed through `explain`, is the detail), `expired` (after `LIMIT`, 900 s: GitHub's
device codes live 15 minutes), `cancelled`.

**The CLI's wording was never seen** (that would mean starting a real sign-in). So the code is found by pattern
(`CODE`: `XXXX-XXXX`), the URL by `URL` (one with `/login/device` preferred), with colour codes removed and secrets hidden. If
the CLI says something without both, `wait_for_code` returns after 2 s of quiet and `parsed` is false: `do_line` then passes the
CLI's own last lines on. Check the parsing on the first real connect and adjust `CODE` / `URL` and the fake CLI in the tests.

`do_line` is the one line for the person: the URL, the kind and host, the code and until when it is valid. The command prints
it first (on stderr with `--json`); the page shows it with the code, a copy button and a link.

The route `POST .../connect` joins a flow for the same host that is still waiting (the same code) or that was approved
while nobody waited (`unreported_success`: the person approved before the agent ran `connect` again), answers 409 with
`answer: --again` when uiagent is connected already (the command turns it into exit 2), else cancels any older flow, saves the
host and starts a new one. `GET .../connect?wait=S` blocks until the flow ends, at most S seconds (60 at most); the command polls
it until its `--timeout`. A connected flow is proven by `status --deep` (an ACP session, no prompt), which lists the models;
refused there means exit 1 with the reason explained.

## The token way and the environment

- `connect --token-file FILE|-` posts the token to `/api/providers/copilot/token` (the route the page's token box uses):
  `check_token` refuses a classic `ghp_` token before anything runs; `copilot login --with-token [--host]` gets it on stdin.
  An error from the CLI has the token replaced and `hide_secrets` applied. The token is never an argument, never logged by
  the engine (the request log names paths only), never stored by uiagent.
- `COPILOT_GITHUB_TOKEN`, `GH_TOKEN` and `GITHUB_TOKEN` override any sign-in in Copilot CLI. `Cli.environ()` leaves them out
  of every Copilot uiagent starts, except the one named by the setting `copilot_token_env` (set by `connect --use-env NAME`,
  cleared by `disconnect`). `status` lists by name the ones set in the engine's environment and says they are ignored.

## Disconnect

`disconnect` removes `lastLoggedInUser` and `loggedInUsers` from uiagent's own `COPILOT_HOME\config.json` and keeps the rest of
that file. The token in the Windows credential store stays, because the person's own Copilot CLI may use the same entry
(research §3); without the account in the config, uiagent's Copilot counts as signed out *(inferred from the CLI's help, not
seen with a real account)*. With `copilot_signin=shared` it is refused: it would sign out the person's own Copilot. `provider
logout copilot` stays exit 1 and points here.

## Policy errors

`explain` adds what to do when Copilot's or GitHub's message matches a known account or policy problem (`POLICY`: Copilot CLI
turned off by an organization or enterprise policy, no seat, SAML SSO, IP allow list, fine-grained tokens restricted, bad
credentials). The patterns are loose: the real messages were not all seen. The manual's table lists the same cases for the agent.

## Studio's Settings

The Copilot card: when no CLI is there, **Install Copilot CLI** (`POST .../install`, `copilotcli.install`, the same as `provider
install copilot`; the parity test lists the route as an exception because the command runs it in its own process). Else the
choice **Personal or company on github.com** / **Enterprise on GHE.com** (with the host field), **Connect** (the device flow,
with the code on the page until it ends), **Use a token**, **Test connection** (`status?deep=1`) and **Disconnect**. A flow a
command started shows when Settings opens.

## Checks

- `tests/unit/test_command_connect.py`: the device flow with a fake CLI (URL and code as text and `--json`, joining, approval,
  timeout, expiry, cancel, unparsed output, policy refusal at login and at the session), GHE.com and GHE Server hosts,
  already connected (exit 2), the token way (file, stdin, classic refused, refused token not repeated), environment tokens
  left out unless chosen, disconnect touching only uiagent's config, no CLI, the sanitizer on the new output, the page's install
  route.
- `tests/integration/test_exe_copilot.py` `test_connect_by_the_device_flow_with_a_fake_cli` (`UIAGENT_EXE`): the same through
  the built exe from a clean data folder.
- No test signs a real account in or out, or starts a real device flow.
