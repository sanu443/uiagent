# uiagent Studio

Read this when you work on `uiagent/studio/` or `uiagent/script.py`, or need to know how the GUI reaches
an LLM. Why it is built this way: [adr/0002-studio-local-pwa-over-cli-providers.md](adr/0002-studio-local-pwa-over-cli-providers.md).
Terms (App Model, Capability, Script …): [GLOSSARY.md](../GLOSSARY.md).

## What it is

A desktop app for people, on top of everything else in uiagent. It looks like a chat app: one main area
and one sidebar (right by default; Settings moves it left; it can be hidden). Labels use the glossary terms.

The sidebar, top to bottom: the **App switcher** (register the program to automate: executable, process,
window title, an optional docs folder, its App Model folder), **New chat**, **App Model**, then **Scripts**
grouped by area, then **Chats** of this app, then the providers' sign-in state and Settings.

The main area shows one of:

1. **Chat**: talk to GitHub Copilot or Claude about the app. The header picks provider and model. The
   agent's working folder is the App Model and the uiagent MCP server is attached. The composer's
   **Tools** menu picks which uiagent tools this chat may use (see [Tools](#tools-per-chat)). When asked
   to automate something the agent answers with a **Script**; its code block has **Save as Script**, which
   asks for title, group and Parameter file values. A new chat starts centred with suggestions, like
   ChatGPT; each chat keeps its own provider, model and tools.
2. **Script**: editor with highlighting, the **Parameter file** values, **Run Script** with
   the step list and console, Save, Delete, status (`draft`/`verified`/`failing`), and a "Command" button
   that copies the command line.
3. **App Model**: counts (States, described, verified Capabilities, Frontier left, pruned by Triage), the
   Knowledge status bar, and a reader (app index → area guides → Capabilities → Screen cards), plus the
   **Explore** dialog (Survey / Goal / Practice). Explore returns 501 until the Exploration backend is
   wired in (see [Next steps](#next-steps)).

```powershell
py -m uiagent studio                  # server on 127.0.0.1:8770 + an Edge/Chrome app window
py -m uiagent studio --no-window      # server only; open http://127.0.0.1:8770
```

Edge can install it (address bar → "Install uiagent Studio"): it is a PWA with a manifest and service
worker, so it gets its own taskbar icon and window. The server must still be running.

## Layout

```
browser (static/: index.html, app.js, md.js, app.css, sw.js, manifest)    vanilla JS, no build
   │ fetch JSON / Server-Sent Events, header X-Studio: 1
   ▼
server.py   ThreadingHTTPServer on 127.0.0.1; routes /api/*; one warm CLI conversation per chat (LRU, at most 4)
   ├─ store.py      apps.json, settings.json, App Model summary/pages, Scripts on disk, native pickers,
   │                Parameter files, the agent's brief (system_prompt + SCRIPT_TEMPLATE)
   └─ providers.py  CopilotConversation (copilot --acp) / ClaudeConversation (claude -p stream-json),
                    sign-in status/login/token/logout; both start `python -m uiagent mcp` as MCP server
```

Standard library only (the project rule: nothing but pywinauto). The API is listed in `server.py`'s
docstring; that list is the reference.

| File | Owns |
|---|---|
| `uiagent/studio/server.py` | HTTP routes, SSE streaming of chat and Script runs, `Conversations` registry, host/header guard, `open_window` |
| `uiagent/studio/providers.py` | The two CLI conversations and their event mapping; the tool list (`all_tools`: read or act, from `mcp_server.TOOLS`; `READ_TOOLS`) and the CLI flags that enforce a chat's tools; `status`, `login`, `login_with_token`, `logout` |
| `uiagent/studio/store.py` | Studio state, App Model reading (`model_summary`, `read_page`), Script and Parameter file CRUD, `pick`, `system_prompt(app, tools)` |
| `uiagent/studio/static/` | The UI. `app.js`: state `S`, one render function per region (`renderSidebar`, `renderChatView`/`renderComposer`, `renderScriptView`, `renderModel`), chats in localStorage; `md.js`: escaping Markdown renderer |
| `uiagent/studio/sample/eclipse/` | Hand-written sample App Model (from the verified Eclipse recipes) for the "Load sample" button |
| `uiagent/script.py` | Script helpers used by generated scripts: `header`, `with_header`, `params` (reads the Parameter file), `step` |

## Providers and sign-in

Studio never handles a password or API key. Each CLI signs in by itself and keeps its token in the
Windows credential store; Studio only starts the CLI's login and reads its status.

| | GitHub Copilot | Claude Code |
|---|---|---|
| Process | `copilot --acp` (Agent Client Protocol, JSON-RPC on stdio), one per chat | `claude -p --input-format stream-json --output-format stream-json` |
| Sign in | "Sign in with browser" runs `copilot login [--host]` in a console; or a fine-grained PAT ("Copilot Requests" permission) through `copilot login --with-token` | "Sign in" runs `claude auth login` in a console |
| Status | `~/.copilot/config.json` `lastLoggedInUser`; **Test connection** opens a real ACP session | `claude auth status` (JSON) |
| Enterprise | github.com seats (Business/Enterprise) need nothing. GHE.com data residency: set the host `https://<org>.ghe.com`; Studio passes it as `--host` and `COPILOT_GH_HOST`. Models and policies come from the org (session/new lists only allowed models) | Whatever Claude Code is configured with (claude.ai plan, Console API key, Bedrock/Vertex via its own settings) |
| Models | from `session/new` (`/api/providers/copilot/models`), set with `session/set_config_option` | `sonnet`, `opus`, `haiku` aliases |
| System prompt | none in ACP: sent once, wrapped in `<studio-instructions>`, with the first message | `--append-system-prompt` |

### Tools per chat

The agent always gets file reads in the App Model (and the docs folder via `--add-dir`). No shell, no
file writes: the user saves Scripts from the UI. On top of that each chat has its own set of uiagent MCP
tools, chosen in the composer's **Tools** menu:

- the list comes from `GET /api/tools` (`providers.all_tools()`): every tool in `mcp_server.TOOLS`, each
  marked `read` (in `READ_TOOLS`: `ui_windows`, `ui_snapshot`, `ui_find`, `ui_map`, `ui_capability` …) or
  `act` (`ui_act`, `ui_batch`, `ui_goto`, `ui_explore` …);
- presets None / Read only / Read and act, or one checkbox per tool. "Use for new chats" saves the set
  as `settings.tools` (default: Read only);
- enforced by the CLI, not by the prompt. Claude: `--allowedTools` lists `Read,Glob,Grep` plus the chosen
  `mcp__uiagent__<tool>`, `--disallowedTools` the rest. Copilot: `--allow-tool uiagent(<tool>)` or
  `--deny-tool uiagent(<tool>)` for every tool (deny wins), and the ACP permission handler answers the
  same way. `system_prompt(app, tools)` tells the agent which tools it has.

A refused call shows as a tool row "not allowed in this chat". Changing a chat's model, tools or the
Copilot host starts a new CLI conversation for it (the flags differ); Studio then sends the earlier turns
as `context` with the next message, so the chat goes on.

**Event formats** of both CLIs, and what was measured about them, are in home-repo
`voice-assistant/docs/llm-streaming.md`. The mapping to Studio events is in `providers.py`'s docstring.

## Scripts

A Script is a `.py` file whose first line is the header Studio reads:

```python
# uiagent-script: {"title": "Create a Java project", "group": "Projects", "params": {"project": "Demo"}, "status": "draft"}
from uiagent.script import params, step
from uiagent.session import Session
P = params({"project": "Demo"})        # defaults < UIAGENT_PARAMS (JSON) < --param k=v
s = Session()
with step("attach"):                    # prints ::step ok|fail <s> <name>; a failure exits 1
    s.attach(window="Eclipse IDE", process="eclipse.exe", timeout=10)
```

`group` is the App Model area; `status` is `draft`, `verified` or `failing` (set by the user for now).

The **Parameter file** is `<name>.params.json` next to the Script: the values it runs with. Studio edits it
in the Script view (`POST .../script/params`) and in "Save as Script". `params()` merges, lowest first: the
header's defaults, the Parameter file, `UIAGENT_PARAMS` (JSON), `--param k=v`. So a Script run from a
terminal uses the same values as from Studio.
The agent is told to write exactly this shape (`store.SCRIPT_TEMPLATE`), to take selectors only from the
App Model, Capabilities or a snapshot, and to list where each step's selector came from. A run is
`python <script> --param k=v` (the values shown in the Script view) with `PYTHONPATH` set to the repo, cwd = the App Model; Studio parses `::step`
lines into the step list.

**Careful:** running a Script acts on the real app. A Script on the sample App Model drives whatever Eclipse
is open on this PC.

## State on disk

| Path | Content |
|---|---|
| `%LOCALAPPDATA%\uiagent\studio\apps.json` (`UIAGENT_STUDIO_DIR`) | registered apps |
| `%LOCALAPPDATA%\uiagent\studio\settings.json` | default provider and model, Copilot host, tools for new chats, sidebar side |
| `<App Model>/scripts/<group>/<name>.py`, `<name>.params.json` | Scripts and their Parameter files |
| `<App Model>/flows/…` (before 2026-12) | the old name for `scripts/`: moved there on first access (`store._migrate_legacy`), rewriting the `# uiagent-flow:` header and `from uiagent.flow import` lines; a file already in `scripts/` is never overwritten |
| browser `localStorage`: `studio.chats.<app>` (list: id, title, provider, model, tools), `studio.chat.<app>.<id>` (last 80 messages) | chats; the CLI conversations themselves are not persisted |

## Security

The server binds 127.0.0.1 only. Every request must have Host `127.0.0.1`/`localhost` (blocks DNS
rebinding), and every request that changes something must carry `X-Studio: 1`. A cross-site page can't
add that header without a CORS preflight, which the server never answers. App Model pages and Scripts are
served only from inside their folder (`store._inside`). Chat Markdown is escaped before rendering
(`md.js`).

## Tests

`tests/unit/test_studio.py`: Script header/params/step, the store on temp folders (ids, path guard, sample
counts, prompt per tool set, Parameter file, migration of a pre-rename `flows/` folder), the HTTP API on a free port (guards, save and run a Script,
`/api/tools`, the Explore stub), the conversation registry (one per chat, capped), the CLI flags for a
tool set, and the two providers' event and permission mapping fed with recorded CLI lines. No LLM, no GUI. A live check
against both CLIs was done by hand on 2026-12-11 (read-only chat, read tool allowed, act tool refused).

## Next steps

The agreed target for Script authoring and running (roles, Projects, Script chats on disk, typed
Parameters, import/export) is [.scratch/script-authoring/spec.md](../.scratch/script-authoring/spec.md);
it replaces the `.py` Script format above with a step list ([adr/0003](adr/0003-script-is-a-step-list.md)).
The items below are the earlier list.

1. **Wire Explore** to `uiagent.explore.explore()` in a background thread, streaming the run report;
   needs a Backend for the app's pid and the real Agent (ticket 12).
2. **App Model MCP tools** (ticket 11): `ui_model` (index/area/card by name) and `ui_capability`
   (lookup + verified status), so the agent stops grepping files and Script authoring becomes "compose
   Capabilities, explore the gap".
3. **Script verification**: "Verify in Sandbox" runs the Script in the app's Sandbox and sets `status` from
   the result instead of by hand.
4. Interactive permission prompts (approve one act call from the chat) on top of the per-chat tool set.
