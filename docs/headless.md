# Headless: uiagent without Studio's page

**Headless** means using uiagent through the engine's HTTP API, the command line or MCP instead of clicking in Studio. It says
nothing about two other things, which have their own words ([GLOSSARY.md](../GLOSSARY.md)):

- **Background run** (`--background`): the app is on a hidden desktop, so its windows never appear on the user's screen.
- **Input policy** (`no-input`, `keyboard`, `mouse`): what an action may use. The default, `no-input`, never touches the mouse,
  the keyboard or the focus.

A headless run can be in the background or on the user's desktop, under any input policy; Studio's page has both too.

The engine's HTTP API is the public interface; the command line is a convenience over it, and MCP is for agents that drive an
app ([adr/0005](adr/0005-http-api-is-the-public-interface.md)). How to *use* all of it is in [AGENT_MANUAL.md](../AGENT_MANUAL.md),
which ships with the exe. To work on it, read the guide of your topic:

| Topic | Read |
|---|---|
| The API: its contract (version, errors, questions, `X-Studio` and Host, event streams), finding the engine, adding a route | [api.md](api.md) |
| Commands: the groups, the engine behind them, `--json`, exit codes, adding one, the parity test | [commands.md](commands.md) |
| Sessions: `uiagent call <tool>`, one command per step with the attachment kept | [terminal.md](terminal.md) |
| Background runs: the hidden desktop, an app that is already open, closing what a run started | [background.md](background.md) |
| Conversations: a Script chat with Studio's agent by commands, by its id: send with or without waiting, wait, answer Approvals | [conversations.md](conversations.md) |
| MCP: how a request flows from the agent to the app | [workflow.md](workflow.md); tools and client setup in [README.md](../README.md#tools) |
| The whole tree and the Witness: `uiagent tree`, `--watch` | [tree.md](tree.md) |
| The manual: what it holds, its structure, the test that it names every command, option and MCP tool | [manual.md](manual.md) |
| Run logs: `uiagent test`, `report`, `mcp-config`, what the sanitizer hides, the failure report | [run-log.md](run-log.md) |
| Copilot: the CLI that comes with uiagent, and connecting it to a personal or company account (`provider connect`) | [copilot-cli.md](copilot-cli.md), [copilot-connect.md](copilot-connect.md) |
| Testing the built exe as a black box: the suite, its groups, the Box and the Witness, adding a test | [blackbox-tests.md](blackbox-tests.md) |
| Input policy: the three values and the cap of a PC | [README.md](../README.md#input-policy); code: `policy_name` and `check_cap` in `uiagent/actions.py` |
