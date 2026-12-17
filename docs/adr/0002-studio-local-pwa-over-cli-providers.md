# 0002: Studio is a local PWA served by stdlib Python, talking to LLMs through the Copilot and Claude CLIs

Status: accepted, 2026-12-11. Guide: [../studio.md](../studio.md).

## Context

People who are not agents need a GUI: pick the app to automate, chat with an LLM that knows its App Model and
can call uiagent's MCP tools, and manage the resulting scripts. It has to run on locked-down corporate PCs
(no admin, package installs often blocked; uiagent's rule is "only pywinauto"), sign in to GitHub Copilot
including enterprise accounts, or to Claude, and look like a desktop app.

## Decision

1. **A local web app, not Electron or Tauri.** A `ThreadingHTTPServer` (stdlib) serves a vanilla-JS PWA,
   opened in an Edge/Chrome `--app` window and installable from Edge. No Node, no build step, no new package.
   Electron would need Node/npm (not on this PC) and a ~150 MB runtime per install.
2. **LLMs through the vendors' CLIs, not their HTTP APIs.** Copilot runs as `copilot --acp`, Claude as
   `claude -p` with stream-json. The CLIs own sign-in (browser, device or token flow, credential store),
   enterprise hosts and org policy (allowed models, MCP policy), and run the MCP client and tool loop. Studio
   never holds a token, and the reverse-engineered Copilot token exchange that third-party tools use is
   avoided.
3. **The uiagent MCP server is attached per conversation** (ACP `session/new` mcpServers / Claude
   `--mcp-config`), with the App Model folder as the CLI's working folder, so the agent reads the knowledge
   base with its own file tools.
4. **Tool permissions are CLI flags**, set per chat from a tool picker: any subset of the uiagent tools
   (default: the ones that start and read the app). The CLI enforces them (`--allowedTools`/`--disallowedTools`,
   `--allow-tool`/`--deny-tool`), not the prompt.
   No shell and no file writes for the agent; saving Flows is a user action.
5. (Narrowed by [0003](0003-script-is-a-step-list.md): the step list is the source, Python is generated.)
   **Flows are plain Python** with a one-line JSON header (`uiagent/flow.py`), stored in the App Model under
   `flows/<group>/`. They run with no LLM and report steps as `::step` lines.

## Consequences

- Works wherever Python 3.10+, Edge (or Chrome) and one of the CLIs exist; nothing to install for Studio itself.
- Both CLIs must stay installed and signed in; their stream formats are a moving dependency (Copilot CLI
  1.0.125, Claude Code 2.1.345 at the time of writing).
- One warm CLI process per (app, provider): a few seconds' startup on the first message, then fast turns.
- Chat history lives in the browser; the CLI conversation restarts when the model or act mode changes.
  (Superseded by ticket 04, 2026-12-11: chats are saved on disk by the server, a fresh CLI conversation is
  seeded with the chat's history, condensed when long; the agent hands a Script over as a step-list block
  that Studio saves as a draft revision. See [../studio.md](../studio.md#script-chats).)
- The Flow format is now fixed by the header and `uiagent.flow`; the spec's "Flow format out of scope"
  is narrowed to Drift reports and Repair.
