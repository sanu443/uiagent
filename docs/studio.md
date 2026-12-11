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
2. **Script** (a step list, [Scripts](#scripts)): the plain-language steps and **Run**, nothing else.
   **Values** opens the Parameter form (save it as the Parameter file), **Show code** the generated Python.
   A run shows one progress line ("Step 3 of 7: …", then "Passed" or "Failed at step 4: …"); a click on it
   lists each step, a failed one with what was expected and what was found.
   An older hand-written **Python Script** opens in the code editor instead: Parameter file values, Run
   with the `::step` list and console, Save, Delete, status, and a "Command" button.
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
   ├─ scripts.py    Script store: step-list Scripts and their Parameter files on disk
   │     └─ uiagent/script.py   Script runtime (run on a Backend → step events), plain-language steps, generated Python
   ├─ store.py      apps.json, settings.json, App Model summary/pages, Python Scripts on disk, native pickers,
   │                Parameter files, the agent's brief (system_prompt + SCRIPT_TEMPLATE)
   └─ providers.py  CopilotConversation (copilot --acp) / ClaudeConversation (claude -p stream-json),
                    sign-in status/login/token/logout; both start `python -m uiagent mcp` as MCP server
```

Standard library only (the project rule: nothing but pywinauto). The API is listed in `server.py`'s
docstring; that list is the reference.

| File | Owns |
|---|---|
| `uiagent/studio/server.py` | HTTP routes, SSE streaming of chat and Script runs (`_run_steps`: step-list Scripts in-process; `_run_script`: Python Scripts as a subprocess), the injectable `backend_factory`, `Conversations` registry, host/header guard, `open_window` |
| `uiagent/studio/scripts.py` | Script store: `list_scripts`, `get`, `save` (create when no id), `delete`, `values`, `save_values`, `code` |
| `uiagent/studio/providers.py` | The two CLI conversations and their event mapping; the tool list (`all_tools`: read or act, from `mcp_server.TOOLS`; `READ_TOOLS`) and the CLI flags that enforce a chat's tools; `status`, `login`, `login_with_token`, `logout` |
| `uiagent/studio/store.py` | Studio state, App Model reading (`model_summary`, `read_page`), Script and Parameter file CRUD, `pick`, `system_prompt(app, tools)` |
| `uiagent/studio/static/` | The UI. `app.js`: state `S`, one render function per region (`renderSidebar`, `renderChatView`/`renderComposer`, `renderStepsView` (step-list Script) / `renderScriptView` (Python Script), `renderModel`), chats in localStorage; `md.js`: escaping Markdown renderer |
| `uiagent/studio/sample/eclipse/` | Hand-written sample App Model (from the verified Eclipse recipes) for the "Load sample" button, with one step-list Script |
| `uiagent/script.py` | Script runtime: `normalize`, `say`/`steps_text`, `run`, `generate`, `main`, `backend_for`; and the helpers of Python Scripts: `header`, `with_header`, `params` (reads the Parameter file), `step` |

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

A Script is a **step list** ([adr/0003](adr/0003-script-is-a-step-list.md)) in the Capability step schema
([app-model/practice.md](app-model/practice.md#capability-format-capabilitiesnamejson)), stored as
`<App Model>/scripts/<id>/script.json`:

```json
{"title": "Create a Java project", "group": "Projects", "status": "draft",
 "app": {"window": "Eclipse IDE", "process": "eclipse.exe"},
 "params": [{"name": "project", "label": "Project name", "default": "Demo"}],
 "steps": [{"do": "menu", "value": "File > New > Java Project"},
           {"do": "set_value", "target": "window \"New Java Project\" >> edit[label=\"Project name\"]",
            "value": "${project}", "expect": [{"target": "... >> button \"Finish\"", "state": "enabled"}]},
           {"do": "expect", "target": "treeitem \"${project}\"", "state": "exists", "say": "Check the project is there"}],
 "postcondition": [{"target": "tab \"Package Explorer\" >> treeitem \"${project}\"", "state": "exists"}]}
```

- **Steps:** the Practice Runner's `do`s (`menu`, `click`, `set_value`, `select`, `toggle`, `check`/`uncheck`,
  `expand`, `close`, `wait` with `state` exists/gone) plus `expect` (one condition, or `checks: [...]`);
  an action may carry recipe-style `expect` conditions checked right after it. States: exists, gone,
  enabled, disabled, checked, unchecked (and `value`). `timeout` per step or condition (default 10 s).
- **Parameters** (`params`): `{name, label?, default}` for now; a Capability's `{name: {example}}` is accepted.
  Every `${name}` in the steps must be a Parameter, or saving is refused (400).
- **Plain language:** each step's own `say`, else generated (`script.say`: "Type {project} into Project
  name", "Wait for New Java Project to close"). The postcondition shows as the last steps ("Check that …").
- **Values** a run uses, lowest first: Parameter defaults < the Parameter file (`scripts/<id>/values.json`,
  `POST .../scripts/<id>/values`) < the values sent with the run.

**Runtime** (`uiagent.script.run(script, values, backend)`): fills in the values, runs each step through the
Practice `Runner` on a Backend (no deny list: it is the user's own Script), and yields events: `start`
(`total`, `steps`, `values`), `step` (`index`, `text`, `ok`, `seconds`; a failure adds `expected` (the
selector and state the step needed), `found` (what was there, with the windows open at that moment) and
`change`), and `done` (`ok`, `failed_step`). It stops at the first failure. Studio runs it in-process and
streams the events as SSE; the Backend comes from the server's `backend_factory(app, script)` (tests inject
`tests/unit/scriptapp.py`), else `script.backend_for` attaches to the app's window/process (the Studio app's
`window`/`process` fill in what the Script leaves out) and uses `explore.config.make_backend`.

**Generated Python** (`GET .../scripts/<id>/code`, "Show code"; later export) embeds the step list and calls
`uiagent.script.main`, so a terminal run goes through the same `run`:

```powershell
py create_a_java_project.py --param project=Demo          # ::step ok|fail <s> <text>, ::expected / ::found on a failure
py create_a_java_project.py --param project=Demo --json   # one JSON event per line, as Studio receives them
```

Values there come from `params()`: defaults < `<file>.params.json` < `UIAGENT_PARAMS` < `--param`. Exit code
0 passed, 1 a step failed, 2 the app was not found. `UIAGENT_SCRIPT_BACKEND=module:factory` replaces the
Backend (`factory(script)`); the tests run generated files on the fake app this way.

**Python Scripts** (before ticket 03): hand-written `.py` files under `scripts/<group>/` with a
`# uiagent-script:` header, `with step(...)` blocks and a `<name>.params.json` Parameter file. They are not
converted (arbitrary Python can't be read back into steps, which is why ADR 0003 exists); Studio still lists
them (`kind: "python"`), opens them in the code editor and runs them as a subprocess
(`POST .../script/run`), parsing `::step` lines. The chat agent still answers with this format
(`store.SCRIPT_TEMPLATE`, "Save as Script") until Script chats write step lists (ticket 04).

**Careful:** running a Script acts on the real app. A Script on the sample App Model drives whatever Eclipse
is open on this PC.

## State on disk

| Path | Content |
|---|---|
| `%LOCALAPPDATA%\uiagent\studio\apps.json` (`UIAGENT_STUDIO_DIR`) | registered apps |
| `%LOCALAPPDATA%\uiagent\studio\settings.json` | default provider and model, Copilot host, tools for new chats, sidebar side |
| `<App Model>/scripts/<id>/script.json`, `values.json` | a Script (step list) and its Parameter file (`studio/scripts.py`) |
| `<App Model>/scripts/<group>/<name>.py`, `<name>.params.json` | Python Scripts (before ticket 03) and their Parameter files |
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

`tests/unit/test_studio_scripts.py`: step-list Scripts through the HTTP API with the fake app
(`tests/unit/scriptapp.py`, injected as `backend_factory`): save, run with values → ok events and the
project in the fake app; a failing step stops the run with expected vs found; a failing postcondition;
the generated Python run as a subprocess (`--json`, `UIAGENT_SCRIPT_BACKEND`) gives the same step results;
validation, Parameter file, listing next to Python Scripts, guards, delete.

## Next steps

The agreed target for Script authoring and running (roles, Projects, Script chats on disk, typed
Parameters, import/export) is [.scratch/script-authoring/spec.md](../.scratch/script-authoring/spec.md);
Done: Scripts are step lists with a runtime and generated Python (ticket 03). The items below are the
earlier list.

1. **Wire Explore** to `uiagent.explore.explore()` in a background thread, streaming the run report;
   needs a Backend for the app's pid and the real Agent (ticket 12).
2. **App Model MCP tools** (ticket 11): `ui_model` (index/area/card by name) and `ui_capability`
   (lookup + verified status), so the agent stops grepping files and Script authoring becomes "compose
   Capabilities, explore the gap".
3. **Script verification**: "Verify in Sandbox" runs the Script in the app's Sandbox and sets `status` from
   the result instead of by hand.
4. Interactive permission prompts (approve one act call from the chat) on top of the per-chat tool set.
