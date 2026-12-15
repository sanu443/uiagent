# 04: MCP in the background

**What to build:** `uiagent mcp --background` gives an agent the accessibility tools for apps on the hidden desktop, including starting the app there. `mcp-config --background` writes the client entry, and Studio chats can use the same mode.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 01 (Run a Script in the background)

**Status:** ready-for-agent

- [x] Claude Code, started with that config, starts Notepad++ in the background, types text and reads it back
- [x] The MCP handshake and all tools work over stdio on the hidden desktop, from source and from the exe
- [x] An agent can start a registered app through MCP, with the same already-open rule as ticket 01
- [x] A Studio chat in background mode reaches the app on the hidden desktop; its safety mode and Approvals still apply
- [x] The run log and `report` work as before

## Comments

### 2026-12-15, implementation

[docs/background.md](../../../docs/background.md), "An agent in the background (MCP)", explains it.

**For tickets 03, 06 and others**

- `background.detach(args, desktop=None, log=None, cwd=None, env=None)` starts `uiagent <args>` without waiting and returns a
  `Detached` (`pid`, `poll()`). It outlives its starter, holds none of its pipes, and leaves its job, so `save` never records
  it as an app. From the exe, `pid` is the one-file unpacker, the parent of the real process.
- `engine.ensure(background=True)` / `uiagent engine start --background`: the engine on the hidden desktop. `EngineError`
  (exit 1) when one already runs on another desktop, since there is one per data folder. `/api/engine` now has `desktop`.
- An engine must not call `track` in its own process: the provider CLIs it starts would be recorded as apps and closed by
  `background close`. An app it starts on the hidden desktop is therefore not in `background list` yet; ticket 06 decides
  (for example, start it from a short `background.run` child that calls `track`, `start`).
- The MCP server does call `track`, at the first app it starts: its children are apps. `save` after the app is up and at the end.
- `registered.find(name)` / `registered.start(session, app, new_instance)` are the start-or-attach of `ui_start`. A session host
  can use them as they are. `AlreadyOpen.fact` is the question without the command line's flags.
- `actions.check_cap` refuses the `keyboard` and `mouse` policies on the hidden desktop, also for Scripts.

**Decisions**

- The agent gets a new tool, `ui_start`. An app open elsewhere is a tool error that tells it to ask the user; `new_instance=true`
  is the one answer it can give. Working in the open copy needs a server without `--background`.
- In a Studio chat `ui_start` starts only the chat's app. In `ask` mode a second instance needs an Approval. In `sandbox` mode
  it never starts one, because a fresh instance may open a real Project.
- A background chat is always in `ask` mode unless the engine is on the hidden desktop too: what an engine on the user's
  desktop sees of the app is another copy.
- `mcp-config` now writes `"type": "stdio"`. Claude Code skips a server of type `local`; Copilot CLI's `mcp get` accepted both.

**Fixed on the way**

- `ui_batch` reported a batch that had run as failed when the read after it hit a closing window (about 1 in 3 on the hidden
  desktop with the demo app). It now waits that out, as `ui_act` did.
- `background close` did nothing for an app behind a `.cmd` that waits for it. It now closes the recorded children too.

**Checked**

- `tests/integration/test_mcp_background.py`, from source and with the built exe: every tool over stdio on the demo app, with
  the run log and `report`; the question; no server left when its client is killed. Two tools were checked only for their
  refusal: `ui_learn` (no agent configured) and `ui_note_screen` (a screen not in the App Model).
- The same file with `UIAGENT_BACKGROUND_CHAT=1`, source and exe, Claude Sonnet: Claude Code with the `mcp-config --background` file
  started Notepad++, typed and read back the text; a Studio chat did the same from an engine on the user's desktop, and its
  Run > Run... waited for an Approval, which was denied. Notepad++ never had the foreground; its tabs and notes are unchanged.
- The detached launcher and the engine with its login console on the user's desktop (a fake `claude`), source and exe.

**Not verified**

- A chat with Copilot. The "In the background" box in a chat's Tools menu was not clicked in a browser (the JS parses and
  its route is tested).
- The question with a copy open on the user's own desktop: a second hidden desktop stood in for it.
- A Sandbox chat on a real app with the engine on the hidden desktop (unit test only).
