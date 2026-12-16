# uiagent Studio

Read this when you work on `uiagent/studio/` or `uiagent/script.py`, or need to know how the GUI reaches
an LLM. Why it is built this way: [adr/0002-studio-local-pwa-over-cli-providers.md](adr/0002-studio-local-pwa-over-cli-providers.md).
Terms (App Model, Capability, Script …): [GLOSSARY.md](../GLOSSARY.md).

## What it is

A desktop app for people, on top of everything else in uiagent. It looks and behaves like ChatGPT's web app: one
sidebar on the left (Settings can move it right; it can be hidden) and one main area, ChatGPT's neutral greys,
16 px conversation text, pill buttons, and little on screen at once: anything secondary sits behind a menu or a
click. Labels use the glossary terms. Making a Script is expected to happen mostly with an agent (in a Studio chat,
or outside Studio in the workspace folder with Copilot CLI or Claude Code); Studio's main job is to **run** them.

The sidebar, top to bottom: the **App switcher** (its menu: switch app, **App Model**, **Import a Project…**, App
settings, **Add an app…**, Run view, Import a Script, the Eclipse sample), **New chat**, then **Scripts** (the
general ones, titles only; **+** is "New script"; a search box past 8), then **Projects** (only when the app has
some; a click opens the Project and unfolds its own Scripts, [Projects](#projects)), then the app's own **Chats** (a
Script's chats sit behind its page's menu), and **Settings** at the bottom with a dot for the agents' sign-in.

**One-click Run.** Each Script in the sidebar shows **▶** on hover: one click opens it and runs it with its
default values (`quickRun`: the default Parameter file, else the defaults). Only when those values can't run, or a
step is marked dangerous, does the usual preview open, because then the user has to decide. A Python Script runs
with its Parameter file.

**Add an app** is one search box: type the program's name and pick one of the programs found on this PC
(`GET /api/programs?q=` → `store.find_programs`: Start menu shortcuts, the App Paths registry, PATH, the Start
menu's packaged apps as `shell:AppsFolder\<AppID>`, and Windows' own URI apps such as Settings → `ms-settings:`).
The pick fills Executable, Name, Process and Main window title under **Details** (folded; Browse there for a
program that has no shortcut). There is no documentation field: every app's docs live in **one folder** for all
apps (Settings → Documentation folder, `store.docs_root`: `UIAGENT_DOCS_ROOT`, else the `docs_root` setting, else
`%LOCALAPPDATA%\uiagent\docs`), in a subfolder named after the app's id, created when the app is saved.

**Store-style apps (Windows Settings).** Their exe run directly opens no window, so the Executable is a URI:
`ms-settings:` (or a page, `ms-settings:display`). Studio opens it through the shell (`store.is_uri` / `start_uri`,
used by `runs.launch` and `projects.restart`) and leaves Process empty by default. The window belongs to
`ApplicationFrameHost.exe`, not `SystemSettings.exe`: use Process `ApplicationFrameHost.exe` (or none) and Main window
title `^Settings$`. On this PC its page content is not readable at all (limitations.md B6), so Settings Scripts can't run yet.

The main area shows one of:

1. **Chat**: talk to GitHub Copilot or Claude about the app. The header picks provider and model. The
   agent's working folder is the App Model and the uiagent MCP server is attached. The composer's
   **Tools** menu picks which uiagent tools this chat may use (see [Tools](#tools-per-chat)). When asked
   to automate something the agent answers with a **Script** (a step list in a `uiagent-script` block),
   which Studio saves as a draft at once; the chat shows it folded ("Script draft: …", JSON on click) with
   **Open the Script**. "New script" opens such a chat directly ([Script chats](#script-chats)). A new chat
   starts centred with one heading and the composer, like ChatGPT; each chat keeps its own provider, model and
   tools (the composer's chip says "Read-only" or "Can act on the app"), and tool calls stay collapsed until clicked.
2. **Script** (a step list, [Scripts](#scripts)): the title, the plain-language steps and **Run**, nothing else.
   The header's **⋯** menu (`openStepsMenu`) holds the rest, each opening one panel above the steps (closed by
   its chip next to the title): **Values** (the typed Parameter form and its named Parameter files,
   [Parameters](#parameters)), **Chats** (the Script's chats), **Revisions** (compare, roll back, Publish;
   [Revisions](#revisions-and-publish)), **Run history**, **Show code** (the generated Python), **Test run** and
   **Run on a Project…**. Run is disabled while the values are invalid; it runs at once with the current values
   like the sidebar's ▶, and shows the preview first only for invalid values or dangerous steps ([Running](#running)).
   A run shows one progress line ("Step 3 of 7: …", then "Passed" or "Failed at step 4: …"); a click on it
   lists each step, a failed one with what was expected and what was found.
   A **Python Script** (written by an agent outside Studio, or an older hand-written one) opens on the same kind
   of page (`renderScriptRunPage`): its description, **Run**, then one result line and its printed output. Its **⋯**
   menu has **Values** (the Parameter file: edit, "Save as default"), **Edit code** (the code editor with Save,
   Delete, status; **Done** goes back) and **Copy command line**.
3. **App Model**: a reader (app index → area guides → Capabilities → Screen cards; online research and Project
   profiles from the index), plus **Explore…** ([Exploration jobs](#exploration-jobs-and-web-research)). The
   counts (States, described, verified Capabilities, Frontier left, pruned) and the Knowledge status bar are
   behind **Details**. Its header also has **Export** (the whole App Model as one
   zip with the app version, `GET .../model/export`) and **Import…** (a zip merged in, the higher
   Knowledge status per item wins, `POST .../model/import`); the format and merge rules are in
   [app-model/exchange.md](app-model/exchange.md).
4. **Project** ([Projects](#projects)): its own Scripts, then "Recently used here" (the general Scripts already
   run on it, each with **Run on this Project**) only when there are some, **New script** (a chat whose draft
   belongs to the Project) and **More** (its path, the playground flag, Forget).
5. **Run view** (for Operators; app menu → "Run view", or `#run`): the sidebar lists only published
   Scripts; a Script opens on its Parameter form with Run and Runs. No chats, steps, revisions, code or
   Exploration controls ([Run view](#run-view)). "Studio" at the bottom goes back.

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
   ├─ chats.py      chat store: chats with their full transcript on disk, history for a fresh conversation,
   │                condensing, the agent's Script hand-over block
   ├─ scripts.py    Script store: step-list Scripts, their revisions, publish pointer and Parameter files on disk
   │     └─ uiagent/script.py   Script runtime (run on a Backend → step events), typed Parameters, plain-language
   │                            steps, generated Python
   ├─ runs.py       Run controller: Parameter form (measured options), validation, preview, dangerous steps,
   │                start-or-attach, run records on this PC
   ├─ projects.py   Project registry, Script scope and the Project Parameter, "Recently used here", opening the
   │                run's Project in the running app (ask, open-Project Capability, restart fallback)
   ├─ repair.py     Test runs (playground), a failed run handed to the agent, "needs a passing run"
   ├─ exchange.py   Script export to one zip, import (asks for the app / Project path), `run-script`
   ├─ jobs.py       background jobs: Exploration plans (estimate, then the OK), focused plans from a chat,
   │                web research + Survey of a new app; progress events, reports
   ├─ approvals.py  a chat's safety mode and MCP environment, approval requests and the user's answer
   ├─ store.py      apps.json, settings.json, App Model summary/pages, Python Scripts on disk, native pickers,
   │                Parameter files, the agent's brief (system_prompt + SCRIPT_EXAMPLE)
   └─ providers.py  CopilotConversation (copilot --acp) / ClaudeConversation (claude -p stream-json),
                    sign-in status/login/token/logout; both start `python -m uiagent mcp` as MCP server
```

Standard library only (the project rule: nothing but pywinauto). The API is listed in `server.py`'s
docstring; that list is the reference.

| File | Owns |
|---|---|
| `uiagent/studio/server.py` | HTTP routes (App Model export/import: `_model_export` and the `model/import` route, on `explore/exchange.py`), SSE streaming of chat and Script runs (`_run_steps`: step-list Scripts in-process; `_run_script`: Python Scripts as a subprocess), a chat turn (`_chat`, `_with_script`, `_take_script`, `_condense`), the injectable `backend_factory`, `conversation_factory` and `conversations` (else `default_factory` and the `CONVS` registry), host/header guard, `open_window` |
| `uiagent/studio/engine.py`, `client.py` | The server as a process and the client of its API: [The engine and the commands](#the-engine-and-the-commands) |
| `uiagent/studio/chats.py` | Chat store: `create`, `get`, `save`, `patch`, `delete`, `list_chats` (the app's or one Script's), `attach` / `detach_all` (move under a Script and back), `add_event` (provider event → transcript), `history`, `condense`, `extract_script`, `SUMMARY_SYSTEM` |
| `uiagent/studio/scripts.py` | Script store: `list_scripts`, `get`, `save` (create when no id; always a new revision), `delete`, `values`, `save_values`, `code`, `revisions`, `revision`, `compare`, `rollback`, `publish`, `published`; Parameter files `sets`, `save_set`, `delete_set`, `set_values`; `local_dir` (this PC's data about a Script) |
| `uiagent/studio/projects.py` | Projects: `list_projects`, `get`, `save` (import / rename / playground), `delete`, `playground`, `page` (`scripts_of`, `recent`); scope: `scoped` (the agent's Script → general or a Project's, with the marked Project Parameter), `project_param`, `context` (tells the agent the chat's Project); running: `run_body`, `form`, `from_values` / `by_path` (the run's target from the marked Parameter), `detect`, `shows`, `capability`, `open_in_app`, `start_command`, `restart`, `ensure_open`, `Ask` (a 409 question) |
| `uiagent/studio/exchange.py` | Script export/import: `export_script` (the zip), `read` (zip guard, format check), `import_script` (`NeedsInput` = a 409 question for the app or Project path), `not_verified` / `view` (`not_verified_on_version`), `installed_version`, `run_zip` (`py -m uiagent run-script`) |
| `uiagent/studio/repair.py` | Test runs and repair: `test_body` (playground or a warning), `failure` (a failed run as the agent's message), `seed` / `chat_for` / `take_pending`, `revision_extra`, `needs_run` / `view`, `run_passed`, `check_publish`, `has_model` |
| `uiagent/studio/jobs.py` | Exploration and research jobs: `Jobs` (registry, `start`, `cancel`, `stream`), `Job`, `estimate` (A14 figures), `plan`, `run_exploration`, `run_research`, `after_add` (a new app's research job), `extract_plan` / `take_plan` (the agent's `uiagent-explore` block), `route`, `BRIEF`, `default_backend` / `default_agent` |
| `uiagent/studio/approvals.py` | Safety per chat: `safety_mode` (playground Project or `sandbox: true` → `sandbox`, else `ask`), `mcp_env` / `for_chat`, `brief`, `announce` (approval events after a turn), `route` |
| `uiagent/studio/runs.py` | Run controller: `form`, `resolve` (measured options, required), `prepare` (values, errors, preview, `danger`), `start_or_attach`, `launch`, `Recorder`, `list_runs`, `get_run` |
| `uiagent/studio/providers.py` | The two CLI conversations and their event mapping; the tool list (`all_tools`: read, learn or act, from `mcp_server.TOOLS`; `READ_TOOLS`, `LEARN_TOOLS`), `mcp_server_spec` (with the chat's `mcp_env`) and the CLI flags that enforce a chat's tools; `status`, `login`, `login_with_token`, `logout` |
| `uiagent/studio/store.py` | Studio state, App Model reading (`model_summary`, `read_page`), Script and Parameter file CRUD, `pick`, `system_prompt(app, tools)` |
| `uiagent/studio/static/` | The UI. `app.js`: state `S`, one render function per region (`renderSidebar` (with `quickRun`, the ▶ one-click Run), `renderChatView`/`renderComposer`, `renderStepsView` (step-list Script; `openStepsMenu` is its ⋯ menu; its Values (`valuesHtml`/`fieldHtml`, `openSetMenu`), Chats, Revisions and Runs panels, `openRunConfirm` (preview), `runSteps`) / `renderScriptView` (Python Script: `renderScriptRunPage`, the code editor behind Edit code), `renderModel`, `renderRunSidebar` (Run view, `S.mode`)), chats loaded from and saved by the server; `md.js`: escaping Markdown renderer |
| `uiagent/studio/sample/eclipse/` | Hand-written sample App Model (from the verified Eclipse recipes) for the "Load sample" button, with one step-list Script |
| `uiagent/script.py` | Script runtime: `normalize`, `say`/`steps_text`, typed Parameters (`coerce`, `problems`, `required`, `concrete`, `window_of`), `run`, `generate`, `main`, `backend_for` (`AppNotRunning`); and the helpers of Python Scripts: `header`, `with_header`, `params` (reads the Parameter file), `step` |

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
file writes: Studio saves the Script the agent hands over in its answer ([Script chats](#script-chats)). On top of that each chat has its own set of uiagent MCP
tools, chosen in the composer's **Tools** menu:

- the list comes from `GET /api/tools` (`providers.all_tools()`): every tool in `mcp_server.TOOLS`, each
  marked `read` (in `READ_TOOLS`: `ui_windows`, `ui_snapshot`, `ui_find`, `ui_map`, `ui_capability` …),
  `learn` (in `LEARN_TOOLS`: the `ui_note_*` knowledge writers, which write structured entries into the App
  Model, never files; [The agent acting in a chat](#the-agent-acting-in-a-chat)) or `act` (`ui_act`,
  `ui_batch`, `ui_goto`, `ui_explore` …);
- presets None / Read only / Read and act, or one checkbox per tool. "Use for new chats" saves the set
  as `settings.tools` (default: Read only). A **Script chat** (New script, or a chat about a Script) starts
  with every tool, act tools included: the safety mode, not the tool list, keeps a real Project safe;
- enforced by the CLI, not by the prompt. Claude: `--allowedTools` lists `Read,Glob,Grep` plus the chosen
  `mcp__uiagent__<tool>`, `--disallowedTools` the rest. Copilot: `--allow-tool uiagent(<tool>)` or
  `--deny-tool uiagent(<tool>)` for every tool (deny wins), and the ACP permission handler answers the
  same way. `system_prompt(app, tools)` tells the agent which tools it has.

A refused call shows as a tool row "not allowed in this chat". Changing a chat's model, tools or the
Copilot host starts a new CLI conversation for it (the flags differ); Studio then sends the chat's history
from disk with the next message, so the chat goes on.

### The agent acting in a chat

Ticket 13 (`studio/approvals.py`, `explore/gate.py`, `explore/knowledge.py`). Each chat's uiagent MCP server is
started with `mcp_env(app, chat)`: `UIAGENT_APP_MODEL` (the app's App Model folder), `UIAGENT_SAFETY` and
`UIAGENT_APPROVALS` (`<Studio folder>/approvals/<app>/<chat>/`), `UIAGENT_APP_WINDOW` / `UIAGENT_APP_PROCESS` (the
app's window pattern and process: `ui_attach` uses them in place of the agent's, so a chat never attaches to another
program or to another instance of the same one, such as the user's own Eclipse beside the playground's; register the
app with a window pattern only its playground instance matches; in `sandbox`, `UIAGENT_APP_PID` pins it to the
instance Studio started on the playground, when it did), `UIAGENT_APP_NAME` / `UIAGENT_APP_EXE` (what `ui_start` starts),
`UIAGENT_MCP_BACKGROUND` for a chat in the background ([background.md](background.md#an-agent-in-the-background-mcp)), and `UIAGENT_MAX_POLICY` when Studio has it (no
keyboard/mouse fallback for the chat's agent: README, Input policy). A change of safety mode restarts the chat's CLI
conversation, like a tool change, and a provider may restart the MCP server between turns: a pinned server that is
not attached attaches to the chat's app again by itself before any tool that needs it (`Server._reattach`), so the
agent's next action does not fail with "no application attached".

- **Safety mode** (`safety_mode`): `sandbox` only when the chat's Project (a Script chat's is its Script's
  Project) is the app's playground (`projects.py`, `playground: true`) **and** the running app shows it now
  (`shows_on`: the run's attach and `project_probe`, else a window title with its path or name, else the instance
  Studio started on it, below; checked every turn);
  else `ask` (a real Project, another or unknown Project open, the app not running). In `ask`, `ui_goto` and `ui_learn` (they act by
  themselves) always wait for approval, and `ui_act` / `ui_batch` / `ui_recipe_run`
  refuse any action that changes state (OK, Finish, Apply, Save, Delete, Run, Flash …, such a menu entry,
  committing keys, a Screen card's dangerous control: [app-model/knowledge.md](app-model/knowledge.md#safety-in-a-chat))
  and file an approval request. After the turn Studio sends `approval {request}` and keeps it in the transcript;
  the chat shows "Needs your OK: …" with **Approve once** / **Don't** (`POST .../approvals/<rid> {chat,
  approve}`), and Approve sends "Approved. Go on." so the agent tries the same action again, which then runs
  once (the approval is spent only when the action ran; one that failed before pressing anything, e.g. not attached, no such control, refused by the input policy, keeps it). In `sandbox` everything runs. The brief (`approvals.brief`) tells the agent which mode it is in.
- **The app started on the playground** (`approvals.open_playground`): at a turn of a chat on the playground
  Project, with the app not running and a start command in the App Model profile (`open_project`, or
  `new_instance`), Studio starts the app there as a Test run would and remembers that process
  (`projects.note_started`: pid + process start time, `<Studio folder>/started/<app>.json`). On any other
  Project Studio never starts the app; the agent can, with `ui_start`.
- **Knowledge writers**: `ui_note_screen`, `ui_note_capability`, `ui_note_online`, `ui_note_project` write
  structured entries; the App Model re-renders its pages. The agent still has no file writes; `ui_recipe_save`
  in a Studio chat saves only under the App Model's `recipes/`.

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

- **Steps:** the Practice Runner's `do`s (`menu`, `context_menu`, `click`, `set_value`, `type` and `keys`
  (keystrokes posted to the target's window, headless: `uiagent/keymsg.py`), `select`, `toggle`,
  `check`/`uncheck`, `expand`, `close`, `wait` with `state` exists/gone) plus `expect` (one condition, or `checks: [...]`);
  an action may carry recipe-style `expect` conditions checked right after it. States: exists, gone,
  enabled, disabled, checked, unchecked, selected, expanded, collapsed (and `value`). `timeout` per step or condition (default 10 s).
- **Parameters** (`params`): typed and tied to a control, see [Parameters](#parameters). A Capability's
  `{name: {example}}` is accepted. Every `${name}` in the steps (and every `each`) must be a Parameter, or
  saving is refused (400).
- **Plain language:** each step's own `say`, else generated (`script.say`: "Type {project} into Project
  name", "Wait for New Java Project to close"). The postcondition shows as the last steps ("Check that …").
- **Values** a run uses, lowest first: Parameter defaults < the chosen Parameter file (else the default one)
  < the values sent with the run (not saved).

**Runtime** (`uiagent.script.run(script, values, backend)`): fills in the values, runs each step through the
Practice `Runner` on a Backend (no deny list: it is the user's own Script), and yields events: `start`
(`total`, `steps`, `values`), `step` (`index`, `text`, `ok`, `seconds`; a failure adds `expected` (the
selector and state the step needed), `found` (what was there, with the windows open at that moment) and
`change`), and `done` (`ok`, `failed_step`). It stops at the first failure. Studio runs it in-process and
streams the events as SSE ([Running](#running)); the Backend comes from the server's
`backend_factory(app, script)` (tests inject `tests/unit/scriptapp.py`), else `script.backend_for` attaches to
the app's window/process (the Studio app's `window`/`process` fill in what the Script leaves out) and uses
`explore.config.make_backend`; it raises `script.AppNotRunning` when the app isn't running.

A check (`expect`, `wait`, an action's `expect`, `postcondition`) may carry the keys of `ui_verify` besides `state`
(`script.CHECK_KEYS`). Saving refuses a key or state uiagent doesn't know (`check_conditions`); in a Script saved
earlier that check fails the run, so nothing that was not evaluated counts as passed.

**Generated Python** (`GET .../scripts/<id>/code`, "Show code"; also inside an [export](#export-and-import)) embeds the step list, with the
app's window pattern and process filled in from the app's record (a Script's own `app` values win), and calls
`uiagent.script.main`, so a terminal run attaches to the same app and goes through the same `run`:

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
(`POST .../script/run`), parsing `::step` lines. The agent no longer writes this format; a Python block
in an old chat still offers "Save as Script".

### Parameters

The Author names the values that change; the agent records exactly those (the brief says so, and that a
Parameter asked for later is added by sending the whole Script again: a new revision). A Parameter is
`{name, label, kind, default, required?, options?, source?, target, screen, group?}`:

| kind | form control | value | used in steps |
|---|---|---|---|
| `text`, `longtext` | input, text area | string | `"value": "${name}"` (or inside a selector) |
| `checkbox` | checkbox | bool | `{"do": "check", "target": …, "value": "${name}"}`: ticked when true, else unticked |
| `choice` | drop-down of `options` | one of them | like text |
| `checklist` | one checkbox per option | list | a step with `"each": "name"` runs once per ticked item, `${name}` = that item |
| `file`, `folder` | input + Browse | a path that must exist | like text |

- `target` / `screen`: the control the Parameter fills and that control's window. Missing ones are taken
  from the first step using `${name}` (`script._typed`); so is the kind (`each` → checklist, check with a
  value → checkbox, else text). `group` is the form section; the agent decides the layout.
- **Live options first** (`studio/projectprofile.py`): a choice/checklist whose items depend on the Project (data
  blocks, files) declares `"source": {"list": "<selector of the list/tree control>", "screen"?: "<window>"}`
  (the brief asks the agent to). When the form opens (`POST .../form`: reading the app is an action, so it needs
  X-Studio; a plain `GET .../form` never attaches and uses the cache), and before a preview or run is validated, Studio attaches
  to the running app (the run's `backend_factory`; it never starts the app) and reads that control's item names
  through a read-only Backend: `options_from: "live"`. When the app isn't running, shows another registered
  Project (`project_probe`) or not that list, the options come from the Project's profile (the entry with the same
  `source`, else the same name): `options_from: "cache"` and `options_note` says why and when it was read; with no
  profile entry, the Script's own `options` with the note. With none of these (the app not running and no profile
  entry nor Script options), the items **can't be checked**: a ticked/chosen value is a validation error ("can't check
  the items: … not running …"), so preview shows it and Run is refused (400) until the app runs with the Project open
  or the Project is explored. Nothing ticked passes. This is deliberate: a run must not act on items nobody could
  confirm exist. The Project is the form's `project` / the run's, else the
  Script's own.
- **Options measured by Exploration win** next (`runs.resolve`): for a choice/checklist, the field the
  Required-field probe measured for the same control on the same screen (graph.json
  `states[*].fields[<label>]`, its `options`, else `accepted`); else the Script's own `options`. `required`
  is the Script's, else the probe's measurement, else true except for checkbox and checklist.
- **Validation** is on the server (`script.problems`): required and empty, a choice not among the options,
  checklist items that don't exist, a file/folder path that doesn't exist. `POST .../preview` returns the
  errors per Parameter, and `POST .../run` refuses them with 400 (nothing runs). The UI asks for the preview
  as the values change and keeps Run disabled while there are errors.

**Parameter files** (named sets of values, `scripts.sets`): each is `{scope, id, name, values, default}`.
`author` sets live with the Script (`scripts/<id>/sets/`) and will ship with an export; `operator` sets live
on this PC (`%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\sets\`), so publishing a new revision or
importing the Script again never touches them. One set is the default: the one picked on this PC (an
Operator's choice) wins over the Author's. A run with no `set` uses the default set; values sent with a run
override it for that run only. Studio creates sets in the Author scope, the Run view in the Operator scope
(Values → "Sets…": save to this set, save as a new set, rename, delete, use by default). A `values.json` from
before named sets becomes the Author set "Default".

### Running

`POST .../run {set?, values?, published?, confirm?}` (`server._run_steps`, `studio/runs.py`):

1. `runs.prepare`: the values (as above), the errors (400 if any), the concrete steps (`script.concrete`:
   values filled in, `each` steps repeated) and the **dangerous** ones (`runs.danger`): a step carrying its
   own `danger`, or an action on a control that a Screen card lists under `danger` (knowledge.json
   `cards[<state>].danger`, for the State whose title is the step's window). Any dangerous step and no
   `confirm: true` → 409 `{danger}`; nothing runs.
2. `runs.start_or_attach`: attach (the `backend_factory`); if the app is not running (`AppNotRunning`),
   start it from its path (the server's `app_launcher(app)`, default `runs.launch`: the app's `exe`) and
   attach once it is up (the app's `start_timeout`, default 60 s; while it comes up any attach error counts as
   "not up yet": a just-started Excel failed its first UIA call with a COM error). The stream then begins with `status`
   ("Started …").
3. The step events stream; `done` carries `run`, the id of the record written on this PC
   (`<local_dir>/runs/<id>.json`: when, revision, published, set, values, `started_app`, per-step results
   with expected/found, `ok`, `failed_step`, `error`). A run that could not start is recorded too.

`POST .../preview` is step 1 without running: `{ok, errors, values, steps: [{text, danger?}], danger}`, from
the step list only (no LLM). In the UI, Run opens it as a confirmation: the steps with the values filled in,
dangerous ones marked, and a tick box that must be checked before Run is enabled; Cancel runs nothing.
**Runs** lists this PC's runs (`GET .../runs`, newest first; a click shows one with its steps, `GET
.../runs/<id>`); "Run again with these values" opens the same confirmation with that run's values.

### Projects

A **Project** is a document or workspace the app opens, registered on this PC with its path
(`studio/projects.py`; `POST /api/apps/<id>/projects {path, name?, playground?}`, the path must exist). One
Project per app can be the **playground** (`playground: true`): the app's Sandbox, where Test runs act.

- **Scope** (`script.json`): `"scope": "general"` or `"scope": "project", "project": <id>`. "New script" on a Project
  page creates a chat with `project` (`POST .../chats {project}`); the agent is told which Project once per CLI
  conversation (`projects.context`), and its draft becomes that Project's Script. Every Script the agent hands over
  goes through `projects.scoped`: a Project Script stays on its Project (the agent can't move it), and gets the
  **Project Parameter** if it lacks one: `{name: "project_path", label: "Project", kind: folder|file, project: true,
  default: <path>}`. The brief asks the agent to keep that marked Parameter.
- **Listing**: the sidebar's Scripts are the general ones (`project` null in `GET .../scripts`); a Project lists its
  own (`GET .../projects/<pid>` `scripts`) and **Recently used here** (`recent`): general Scripts whose run records
  on this PC name the Project, most recent first.
- **Run on this Project** (a general Script's **Run on…** menu, or the button under "Recently used here"):
  `POST .../form {project}` and `preview`/`run {project}` fill the marked Parameter with the Project's path; the
  run record keeps `project`. The run's **target** is whatever the marked Parameter holds when it runs
  (`projects.from_values`), so a path typed into it counts too: a registered Project, else an unregistered one
  named by its folder (`by_path`, `project: null` in the record).
- **Starting the app on the target**: when the app isn't running, Studio starts it with the App Model's start
  command when its `profile.json` has one (`"open_project": ["${app_exe}", "-data", "${project}"]`, else
  `"new_instance": ["${app_exe}", "/x"]` for an app whose Projects are folders of documents with nothing to open, such
  as Excel's scratch folder; `projects.start_command`; the server's `app_launcher(app, command)`), and trusts it.
  It remembers the instance it started (`projects.note_started`), so later runs and chats on that Project find it
  open even when no window title names it (`detect` falls back to `started_on`). Without one it starts the
  app plainly; if nothing is open then, it runs the open-Project Capability (status "Opened …"); with no Capability
  either → 409 `project_open {open: null, started: true, can_open: false}` explaining that Studio can't open the
  Project: no step runs on an app with no Project. The user opens it by hand and answers `switch: "here"`.
- **Another Project open**: after attaching, `projects.detect` reads which registered Project the app shows (its path,
  else its folder name, in a window title: a window's UIA Name or its Win32 caption, since SWT names the shell
  after the product, "Eclipse SDK", and only the caption shows the workspace). Another one → 409 `project_open {open, target, can_open, warning}` and
  nothing runs nor is recorded. The UI asks; `switch: "open"` runs the App Model's **open-Project Capability**
  (`capabilities/*.json` with `"opens_project": true`; its Parameter marked `project`, else its first, gets the path)
  in the running app and checks the title again; when there is no such Capability or it failed, the answer is 409
  again with the unsaved-work warning, and only `switch: "restart"` (after the user accepted it) closes the app and
  starts it on the Project (`projects.restart`: taskkill, then `exe <path>`). A stream `status` says "Opened …" or
  "Restarted …". Detection/open/restart are the server's injectable `project_probe`, `project_opener`, `app_restarter`.
  **Unknown Project open**: when `detect` names no registered Project and no window title shows the target's path or
  folder name (`projects.shows`), Studio can't tell what is open → 409 `project_open {open: null, unknown: true}`
  ("may have another Project open"), never a silent run. The user answers Open it / Restart with it, or `switch:
  "here"` ("It is open, run"): they saw the target is open (an app that never names its Project in a title asks every
  time until it gets an open-Project start command or Capability).
- **Project Exploration** (`studio/projectprofile.py`, `explore/project_explore.py`): importing a Project starts a
  job at once (kind `project`, returned as the Project's `job`; the jobs routes stream it): attach to the running
  app (never start it), check that it shows this Project, then read every list-like control (tree, list, table,
  data grid) of every window and the `source` lists the app's Scripts declare, through a Backend that refuses every
  action (`ReadOnly`). The lists become the **Project profile** (`projects/<p>/profile.json` + `profile.md` beside
  the App Model, entries `"by": "exploration"` with their `source` selector; the agent's `ui_note_project` entries
  stay). The app not running or another Project open → the job fails with that on its line and nothing is written.
  `POST .../projects/<pid>/explore` explores again (replacing the last Exploration's entries); `GET
  .../projects/<pid>/profile` returns the profile. Collapsed tree branches and lists on closed screens are not read
  (that would need actions). The UI shows nothing of this yet.
- **Make it general** (ticket 17): asked in a Script chat, the agent first proposes which project-specific values
  become Parameters and asks (the brief); its next Script with `"scope": "general"` moves it to the general Scripts:
  `project` removed, the Project Parameter kept (taken over from the old revision if the agent left it out) with an
  empty default, chosen per run.

### Test runs and repair

The Script page's **Run** (and the sidebar's ▶) runs normally, on whatever the app shows. A **Test run** is
asked for from the page's **⋯** menu (`run {test: true}`, `studio/repair.py`): it runs on the
playground Project when there is one; without one the server answers 409 `no_playground {warning}` and the UI asks
before `confirm_real: true` runs it on the real app/Project. "Run on…" a Project (or Run from a Project page) is
still a Test run for the Author: on the playground it just runs; on a real Project the server answers 409
`real_project {warning}` and the UI asks before `confirm_real: true`; a failure goes into the Script chat like any
Test run. Run, ▶ and the Operator's Run view run normally (no `test`).

- **A failed Test run** goes into the Script's most recent chat (a new "Repair: …" chat when it has none): the
  chat gets `pending` (the failure: step number and text, Expected, Found, the values) and `repair: <run id>`, the
  stream ends with `repair {chat}`, and the UI opens that chat and sends it; a chat message that is empty sends
  the pending text (`repair.take_pending`).
- **Repair with agent** (a failed run's details, in the progress line or Runs; also in the Run view):
  `POST .../runs/<rid>/repair` makes a new Script chat seeded the same way, with the provider, model and background
  setting of the Script's last chat (`repair.like_last_chat`; `{provider}` in the body, `script repair --provider`,
  chooses another one; without an earlier chat: the settings). When this PC has no App Model (no
  `index.md`, `graph.json`, `knowledge.json` or Capability), 409 `{needs_app_model: true}` with the reason, and no chat.
- **Stays a draft**: a revision the agent makes in such a chat carries `repair`, and a rollback to it does too. Until a
  run of the same content passes on this PC (a run record keeps `content`, a hash of what ran; the number alone
  proves nothing, since records outlive a deleted Script), `GET .../scripts/<sid>` says `needs_passing_run: true` (shown in Revisions) and Publish of it is
  refused (400). Nothing is published by itself. Once a run of it passes, the chat's `repair` mark is cleared
  (`repair.run_passed`), so the chat's later revisions are ordinary drafts.

### Run view

The Operator's view (`S.mode = "run"`, `#run`): `GET /api/apps/<id>/published` lists only Scripts with a
publish pointer, and everything the view asks for passes `published` (`POST .../form {published: true}`, preview
and run `{published: true}`), so it reads, previews and runs the **published revision**, never the draft
(an unpublished Script gives 404). It shows the Parameter form, Run and Runs; no chats, steps, revisions,
code or Exploration controls.

### Revisions and Publish

Every save of a step-list Script is a **revision** (`scripts.save`): the agent's draft (`source: agent`, with
the chat it came from), a save by hand (`user`) or a rollback (`rollback`, `from: n`). Each is kept as
`scripts/<id>/revisions/<n>.json` (`{revision, at, source, chat, from?, script}`), and the newest is also
`script.json`, the current draft that the Author sees and runs. A Script saved before revisions existed gets
its old content as revision 1 (`earlier`) on its next save. Saving a Parameter file is not a revision.

- **Compare** (`GET .../compare?a=1&b=2`, b defaults to the current draft): the two versions as lines (title,
  one line per Parameter, the plain-language steps) with `op` `" "`, `-` or `+`. A step that keeps its words while its
  selector or checks change is shown with what differs: `Answer No  [target: window "Save" >> button "No"]`.
- **Roll back** (`POST .../rollback {revision}`): saves that revision's content again as the newest revision,
  so nothing is lost.
- **Publish** (`POST .../publish {revision?}`, default the current draft) writes the pointer
  `scripts/<id>/published.json` (`{revision, at}`). `GET .../published` is that revision: what Operators will
  run (ticket 09). Later drafts don't move it. `published` / `revision` are in the Script and list responses.

On the Script page all of this is behind **Revisions**.

### Export and import

Ticket 18, `studio/exchange.py` (format and rules in its docstring). **Export** / **Export with chats** sit behind
**Revisions** on the Author's Script page; **Import a Script…** is in the app menu. Nothing on the main screen.

- **Export** (`GET .../scripts/<sid>/export`, `?revision=<n>|draft`, `?chats=1`): one zip
  `<id>.uiagent-script.zip` holding `manifest.json` (app name/window/process/exe name, `app_version` = the installed
  exe's file version, else the App Model's, scope and Project, Parameters, Capabilities used, revision, published),
  `script.json` (the **published** revision by default, else the draft; the app's window/process filled in),
  the Author Parameter files (`sets/`, `sets.json`; never the Operator's), the generated `<id>.py` with
  `<id>.params.json` (the default set's values) and, only with `chats=1`, `chats/<cid>.json`.
- **It runs on its own**, without Studio, an App Model or an LLM: `py -m uiagent run-script <file>.zip [--set NAME]
  [--param k=v] [--json]` (the Author's default set, or the named one; exit codes as the generated Python), or the
  extracted `<id>.py`. Both need uiagent (and pywinauto) on the PC; they attach to the app's window/process.
- **Import** (`POST /api/scripts/import`, body the zip; query `app`, `app_path`, `project_path`): the app is the
  registered one with the export's process (else name). None → 409 `{needs_app}`; the UI asks for the program's
  path and sends `app_path` (must be a file), which registers the app without research or a Survey. A Project Script
  maps to the registered Project with the given (else the Author's) path; none → 409 `{needs_project}`, then
  `project_path` imports it (`projects.save`) and the Script's Project Parameter defaults to it. Same id and title as a
  Script already here → its next revision (source `import`); else a new Script. Author sets are replaced; this PC's
  Operator sets and default are never touched. A published export is published here; chats are added if new.
- **Another app version**: when the export's `app_version` differs from this PC's (`installed_version`, the server's
  injectable `app_version(app)` in tests), `GET .../scripts/<sid>` and `.../published` say
  `not_verified_on_version {exported_on, this_pc}` (a line on the Script page and in the Run view) until a run passes
  on this PC after the import (`<local_dir>/imported.json`).
- Not exported: the App Model (export it on its own from the App Model view, [What it is](#what-it-is)), run records, revisions other than the one
  chosen. The Capabilities used are named in the manifest, not shipped.

## Script chats

Chats are saved by the server (`studio/chats.py`), not in the browser. A chat not about a Script lives in
`<App Model>/chats/<cid>.json`; a Script chat in `scripts/<id>/chats/<cid>.json`, and a Script can have
several. The file holds the config (`provider`, `model`, `tools`, `title`, `script`) and the whole transcript:
`messages` (user `{text}`, assistant `{parts: text | thought | tool {name, input, status, output} | error,
stats, script?}`), plus `summary` once the chat was condensed, `project` for a "New script" on a Project, and
`pending` / `repair` for a failed run waiting to be sent ([Test runs and repair](#test-runs-and-repair)).
The file is written while a turn runs too (after each finished tool call, else at most every 2 s), so a turn
killed half-way (Studio or the CLI stopped) keeps the tool calls and text it got so far.

- **New script** creates a chat with no Script (`POST /api/apps/<id>/chats`). The brief
  (`store.system_prompt`, example `SCRIPT_EXAMPLE`) asks the agent to answer with the whole Script as JSON in
  one fenced `uiagent-script` block, proposing its title, plain-language `say` where needed, and Parameters only
  for values the user named. After the turn, `_take_script` reads the last such block (`chats.extract_script`)
  and saves it: a new Script (the chat moves under it, `attach`) or a new revision of the chat's Script. The
  stream then carries `script {id, title, revision, created}`, or `script_error {error}` when the JSON or the
  steps are invalid (nothing saved; the error stays in the transcript).
- **A chat about a Script** (`POST .../chats {script}`, the Script page's Chats → New chat): before a message,
  the agent is shown the Script as it is now whenever its CLI conversation hasn't seen that version
  (`_with_script`), so a rollback or a change from another chat is never missed.
- **Resume**: a warm CLI conversation stays per chat (`Conversations`); after a Studio restart, a model or tool
  change, or eviction, the next message starts a fresh one and sends `chats.history(chat)` first: the summary,
  then every later turn, tool calls as one line each with input and output cut to `TOOL_CHARS` (300).
- **Condensing** (ticket 10): after a turn, if that history is longer than the setting `chat_context_chars`
  (default 200 000 characters), `chats.condense` keeps the most recent turns that fit in half of it and asks the
  provider once (a separate conversation with no tools, `SUMMARY_SYSTEM`) to summarise the earlier summary plus
  the older turns. The summary is saved as `summary {text, upto, at}` and the chat's CLI conversation is
  restarted, so the next message sends summary + recent turns. The transcript on disk and on screen is never
  shortened. If the summarise call fails, the chat goes on and condensing is tried again next turn.
- Deleting a Script moves its chats back to the app's chats; nothing said is lost.

Tests inject the provider: the server's `conversation_factory(app, provider, model, tools, system)` returns any
object with `start`, `send(text)` (yields provider events), `cancel`, `close`, `proc.alive()`, `models` and
`current_model` (`tests/unit/fakeprovider.py`).

**Careful:** running a Script acts on the real app. A Script on the sample App Model drives whatever Eclipse
is open on this PC.

## Driving Studio headlessly (the Author client)

`studio/author.py` (`py -m uiagent author …`) lets an agent such as Claude Code play the Author with no browser,
one person-like turn per call, through the same routes the page uses. It is how the agent-authored-scripts
spec proves the whole path end to end. It starts the engine itself when none is running:

```powershell
py -m uiagent author apps                             # registered apps;  projects APP  (* = playground)
py -m uiagent author new eclipse --playground --provider copilot   # a Script chat on the Sandbox Project
py -m uiagent author say "Make a Java project called ScriptDemo"   # streamed answer, tool lines, draft / approval
py -m uiagent author approve                          # or deny; `approvals` lists the pending ones
py -m uiagent author script                           # steps in plain words, revision, published; --code: Python
py -m uiagent author test-run --param name=Demo       # each step, expected vs found on a failure
py -m uiagent author say ""                           # a failed Test run waits in the chat: this sends it on
py -m uiagent author publish
```

The client remembers the app, chat and Script in `author.json` in the Studio folder (`--state` to change it), so
each call continues the same conversation; `use CHAT --app APP` resumes an older chat. `--json` after any command
prints its result as one object (`say`: `text`, `script`, `approvals`, `events`; `test-run`: `steps`, `done`,
`repair_chat`). Exit codes: 0 done, 1
failed (a failed Test run, an HTTP error), 2 Studio asks the Author first (dangerous steps → `--confirm`, no
playground or a real Project → `--real`, another Project open → `--switch open|restart|here`). A tool line shows the tool's input even when the
provider sends it only with the call's first event (Copilot's ACP). The rule for a
fair test: say only what a person would say (the task, answers, corrections); never paste selectors or a Script.

## The engine and the commands

**The engine** is Studio's server as a process (`studio/engine.py`): one per data folder, held by a lock. Commands use
the running one, else start `uiagent studio --auto` (no window, outlives the command, output in `engine.log`) on port
8770 (`UIAGENT_STUDIO_PORT`), or a free port when that is taken; `engine.json` says where. Opening Studio while an
engine runs only opens a window on it, unless that engine is on the hidden desktop, where the user would not see what it
starts: an idle one is ended and Studio takes its place, one in use is left alone and Studio says how to end it (exit 1;
`server._replace`). A page that is on such an engine all the same asks about `already_open` like the commands, and
`/api/pick` is refused there. The page holds `/api/engine` open as an EventSource, so the engine knows
how many windows use it: `engine stop` asks first (exit 2, `--force`) while there is one, or when the user started
this Studio. `--url` / `UIAGENT_STUDIO_URL` names another server; such an address is never started.

**The commands** are `uiagent <group> <command>`, one module per group in `uiagent/commands/`:

| Group | Commands |
|---|---|
| `app` | `list`, `find NAME`, `add NAME` or `add [NAME] --exe PATH` (`--research`: web research and a Survey, as the page does), `change APP`, `forget APP`, `sample` |
| `engine` | `status`, `start [--background]` (on the hidden desktop: [background.md](background.md)), `stop [--force]` |
| `project` | `list APP`, `import APP PATH` (`--name`, `--playground`, `--follow`), `show`, `change` (`--name`, `--[no-]playground`), `explore` (read it again), `forget APP PROJECT` |
| `explore` | `plan APP [--mode general, survey or research]` (`--actions`, `--minutes`, `--depth`, `--yes`), `start`, `follow`, `cancel`, `show APP JOB`, `list APP`, `first APP [yes, no or ask]` (the answer to ["explore this app first?"](app-model/explore-first.md)) |
| `model` | `show APP`, `page APP PATH`, `export APP [--out FILE]`, `import APP FILE` |
| `provider` | `status [claude or copilot] [--deep]`, `login P`, `token copilot [--env NAME]`, `logout P`, `models P` |
| `settings` | `show`, `set KEY=VALUE ...`, `tools` |
| `chat` | `list APP [--script S]`, `new APP` (`--[no-]explore`: [explore first?](app-model/explore-first.md)), `show`, `say ... TEXT`, `change` (title, provider, model, tools), `cancel`, `reset`, `delete` |
| `script` | `list APP`, `show [--revision N] [--out F]`, `code`, `save APP FILE [--id S]`, `delete`, `revisions`, `compare A [B]`, `rollback N`, `publish [--revision N]`, `test-run`, `repair RUN [--provider P]` |
| `params` | `list`, `create NAME [--scope operator]`, `change SCOPE/ID`, `delete SCOPE/ID`: Parameter files |
| `operator` | `list APP`, `show`, `preview`, `run`, `history [RUN]`, `export`, `import ZIP`: the Run view, for the published revision (`--draft`: the current one) |
| `python` | `list APP`, `show PATH`, `save FILE [--path P]`, `params PATH`, `run PATH`, `delete PATH`: Python Scripts |

All of them (and `author`) take `--json` and exit with 0 done, 1 failed (also wrong usage), 2 a question to answer,
naming the flag that answers it. A token comes from stdin, a hidden prompt or a named environment variable, never an
argument. The sign-in console opens on the user's desktop (`providers.start_console`) wherever the engine runs.

`chat`, `script` and `params` name the app and the chat or Script in every call, so several can be worked on at once;
`author` remembers one chat. They share the code of a turn and a Test run (`author.Author`). `chat cancel` is for another
terminal: it says whether an answer was in progress. `script save` needs no LLM: the JSON is the step list that
`script show --out` writes, and each save is a revision. `params` refuses a name that the Script doesn't have (the API
drops it) and stores each value as its kind holds it; `--default` is the scope's own default, `--default-here` this PC's
choice, which wins. Approval requests of a `chat say` are answered with `author use CHAT --app APP`, then `author approve`.

`operator run` is a normal run, never a Test run (that is `script test-run`). It prints each step as its event comes and
turns Studio's refusals into an answer: 400 `errors` → exit 1 with one line per Parameter; 409 `danger` → `--confirm`;
409 `project_open` → the `--switch` that can work. Names that are no Parameter are refused here (`params.typed`), since the
API drops them. `operator run` and `python run` take `--background` (`commands.run_in_background`): they need the engine
on the hidden desktop, and end by naming the apps that stay open there ([background.md](background.md)).

**Adding a command:** the interface is described in `uiagent/commands/__init__.py`. Add `commands/<group>.py` with
`register(group)`; nothing else lists it. Call the server with a literal template
(`ctx.api.get("/api/apps/{}/projects", app)`). Test it through `tests/unit/commandline.py` (`Cli`).

**The parity test** (`tests/unit/test_parity.py`, reading the sources with `routes.py`) compares the routes the page
calls with those templates. A route with neither a command nor a line in `tests/unit/parity_missing/<ticket>.txt`
fails, and so does a line whose command exists: delete it. Only `POST /api/pick` and `.../reveal` are exempt for good.

## Exploration jobs and web research

Tickets 11-12 (`studio/jobs.py`; the routes are in its docstring and `server.py`'s). An Exploration runs
`uiagent.explore.explore()` on a background thread into the app's App Model folder; **nothing is attached,
clicked or asked before the user's OK**.

- **General** (App Model → **Explore…** → "The whole app" or "Survey only"; Limits behind a fold):
  `POST .../explore {mode, budget?}` returns a plan `{job}` with `estimate {actions, seconds, tokens, agent,
  text}` ("About 24 min for at most 200 actions, about 1000k tokens."), from ASSUMPTIONS A14: about 7 s per
  Frontier action plus 50 s for the forms, capped by the time budget, and about 5000 tokens per action with an
  Agent. **Start** (`POST .../jobs/<jid>/start`) runs it; Cancel (`.../cancel`) drops it. Defaults: general 200
  actions / 60 min, Survey 60 / 15 min (no LLM), focused 60 / 20 min.
- **In a Script chat the agent explores by itself** (story 11): the brief (`jobs.BRIEF`) tells it to fill a gap
  the App Model has with the read tools and the act tools (`ui_goto`, `ui_act`, `ui_batch`) inside the safety gate
  ([The agent acting in a chat](#the-agent-acting-in-a-chat)) and write it down with `ui_note_*`, without asking
  for an Exploration.
- **Focused** (from a chat, for a larger Exploration the user asks for): the brief asks the agent to turn "explore X, not Y" into one fenced
  `uiagent-explore` block `{"goal", "skip": [...]}`. After the turn `take_plan` makes it a plan: event
  `explore {job}` and a transcript part the chat shows as "Exploration plan: Goal · Skip · estimate" with
  **Start** / Cancel. A malformed block → `explore_error`, nothing planned. The skip list prunes Frontier items
  whose label or window title contains a word (`explore(skip=...)`, reason `skip list: <word>`).
- **From a terminal** (`uiagent explore`, `commands/explore.py`): `plan` prints the estimate and the `start` command;
  only `start`, or `plan --yes`, runs it. `follow` prints each `line` until the job ends (and reconnects when the
  engine ends the stream after an hour); `cancel` works from any other command. Exit 1 when the job failed or was
  cancelled. Plans made in a chat and the jobs of `project import` / `app add --research` are listed and started the same way.
- **An app that isn't running is started on its playground Project** when its `profile.json` has a start command
  (`open_project`, else `new_instance`), as a Test run does; without a playground it starts plainly.
- **An engine on the hidden desktop** ([background.md](background.md)) starts the app there (`default_backend`). When the
  app is open on the user's desktop, `POST .../start` answers 409 `already_open` before anything runs, until
  `{new_instance: true}` (`--new-instance`: the `new_instance` command line of the App Model's `profile.json`).
- **Progress**: `GET .../jobs/<jid>/events` (SSE, read with an EventSource) replays every event and follows the
  job: `status`, `progress {actions, budget, states}`, `done {ok, error?}`, each with `line`. The page shows only
  that line, at the bottom of the window; a click opens the job (`GET .../jobs/<jid>`: the line, Stop while
  running, the report folded). A cancelled running job stops after its current action (`stopped: cancelled`).
- **Adding an app** (the Add an app dialog sends `research: true`): when its App Model was never explored, a
  `research` job starts at once: web research (`explore/research.py`: the provider CLI's web search, `claude -p`
  with only WebSearch/WebFetch, else `copilot -p` with web fetch) into the App Model's `online/` subtree
  ([app-model/knowledge.md](app-model/knowledge.md#online-research)), then a Survey. A failed search is said on
  the line and the Survey still runs. An app already registered gets the same through a plan: `POST .../explore {mode:
  "research"}` (`uiagent explore plan APP --mode research`; the page has no button for it). Cancelling during the
  web search takes effect when the search answers (its findings are kept, no Survey); during the Survey, after its
  current action.
- The Backend is the server's `explore_backend(app)`, else start-or-attach as a Script run does; the Agent is
  `explore_agent(app)`, else `UIAGENT_AGENT` when set, else the `claude` CLI when installed, else none (Survey
  only, shown in the estimate); the web search is `web_search(app)`. Tests inject the fake app, the stub Agent
  and a fake search. Jobs live in memory (the last 20 per app); reports are also saved under the App Model's
  `runs/`.

## State on disk

| Path | Content |
|---|---|
| `%LOCALAPPDATA%\uiagent\studio\apps.json` (`UIAGENT_STUDIO_DIR`) | registered apps |
| `%LOCALAPPDATA%\uiagent\studio\engine.json`, `engine.lock`, `engine.log` | the running engine's address, its lock, the output of the last one a command started (`studio/engine.py`) |
| `%LOCALAPPDATA%\uiagent\studio\approvals\<app>\<chat>\<rid>.json` | a chat's approval requests `{id, tool, action, label, value, text, status}` (`explore/gate.py`) |
| `%LOCALAPPDATA%\uiagent\studio\projects\<app>.json` | the app's Projects `{projects: [{id, name, path, playground, created}]}` (`studio/projects.py`); paths are this PC's |
| `%LOCALAPPDATA%\uiagent\studio\settings.json` | default provider and model, Copilot host, tools for new chats, sidebar side (left by default), `chat_context_chars` (when chats are condensed), `docs_root` (the one documentation folder of all apps) |
| `<App Model>/scripts/<id>/script.json` | a Script (step list, the current draft) (`studio/scripts.py`) |
| `<App Model>/scripts/<id>/sets/<key>.json`, `sets.json` | its Author Parameter files `{name, values}` and the Author's default `{default: key}` |
| `%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\sets\`, `sets.json` | this PC's Operator Parameter files and the PC's default `{default: "<scope>/<key>"}` (never touched by a republish or import) |
| `%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\runs\<id>.json` | this PC's run records (`studio/runs.py`) |
| `%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\imported.json` | `{exported_on, this_pc, at}`: an imported Script made on another app version (`studio/exchange.py`) |
| `<App Model>/scripts/<id>/revisions/<n>.json`, `published.json` | every revision of the Script; the publish pointer |
| `<App Model>/scripts/<id>/chats/<cid>.json` | the Script's chats, full transcript and summary (`studio/chats.py`) |
| `<App Model>/chats/<cid>.json` | chats not about a Script (yet) |
| `<App Model>/scripts/<group>/<name>.py`, `<name>.params.json` | Python Scripts (before ticket 03) and their Parameter files |
| `<App Model>/flows/…` (before 2026-12) | the old name for `scripts/`: moved there on first access (`store._migrate_legacy`), rewriting the `# uiagent-flow:` header and `from uiagent.flow import` lines; a file already in `scripts/` is never overwritten |
| browser `localStorage` | only UI preferences (selected app, folded groups, sidebar hidden, cached Copilot model list). Chats saved there before ticket 04 are not imported. The CLI conversations themselves are not persisted |

## Security

The server binds 127.0.0.1 only. Every request must have Host `127.0.0.1`/`localhost` (blocks DNS
rebinding), and every request that changes something must carry `X-Studio: 1`. A cross-site page can't
add that header without a CORS preflight, which the server never answers. App Model pages and Scripts are
served only from inside their folder (`store._inside`). Chat Markdown is escaped before rendering
(`md.js`).

## Tests

`tests/unit/test_studio.py`: Script header/params/step, the one docs folder and the left sidebar default, `find_programs` (fake sources), the store on temp folders (ids, path guard, sample
counts, prompt per tool set, Parameter file, migration of a pre-rename `flows/` folder), the HTTP API on a free port (guards, save and run a Script,
`/api/tools`, Explore returns a plan), the conversation registry (one per chat, capped), the CLI flags for a
tool set, and the two providers' event and permission mapping fed with recorded CLI lines. No LLM, no GUI. A live check
against both CLIs was done by hand on 2026-12-11 (read-only chat, read tool allowed, act tool refused).

`tests/unit/test_studio_scripts.py`: step-list Scripts through the HTTP API with the fake app
(`tests/unit/scriptapp.py`, injected as `backend_factory`): save, run with values → ok events and the
project in the fake app; a failing step stops the run with expected vs found; a failing postcondition;
the generated Python run as a subprocess (`--json`, `UIAGENT_SCRIPT_BACKEND`) gives the same step results;
validation, Parameter file, listing next to Python Scripts, guards, delete.

`tests/unit/test_studio_chats.py`: chats through the HTTP API with the fake provider
(`tests/unit/fakeprovider.py`, injected as `conversation_factory`; records each conversation's system prompt and
what it was sent): New script → canned answer → titled draft; a broken Script block saves nothing; a chat
survives a restart and the next message sends the earlier turns (tool calls included); several chats per
Script; two agent turns → two revisions, compare, rollback; Publish and later drafts; condensing with a small
`chat_context_chars` (summary + recent turns sent, full transcript kept); large tool outputs cut when re-sent.

`tests/unit/test_studio_params.py` (fake provider + fake app, `scriptapp.py` with a Template combo box,
checkboxes and module checkboxes): an agent turn naming two values → exactly two typed Parameters with target,
screen and group; invalid choice / empty required / missing folder / unknown checklist item → preview errors
and a 400 run that touches no app, valid values → every kind typed or ticked in the fake app; measured options
and required from graph.json; a Parameter added through the chat as revision 2; Parameter files created,
picked, renamed, deleted, the default used; a per-run override changes no set; Operator sets survive a
republish and the Script folder being replaced.

`tests/unit/test_studio_runs.py` (a fake PC: `backend_factory` raises `AppNotRunning` until `app_launcher`
"starts" the app): start when not running, attach when running; the preview with values filled in and no
provider conversation; a Screen card's dangerous controls → 409 and nothing fired, then a confirmed run; run
records (failure point, expected/found) and "Run again" with a record's values; the Run view lists only
published Scripts and runs the published revision, not a newer draft.

`tests/unit/test_studio_projects.py` (fake app with File > Open Project... whose main window title shows the open
Project, and the open-Project Capability in its App Model; `app_restarter` injected): import, a Project chat's draft
is that Project's Script with the marked Project Parameter, listings (general vs own vs "Recently used here"), Run on
this Project fills the path, another Project open → 409 and nothing ran, then opened through the Capability; without
the Capability only a restart after the warning; the same Project open runs without asking; a fresh start passes the
profile's start command, else opens the target through the Capability, else 409 (then `switch: "here"`); a path typed
into the Project Parameter is the target; an unknown Project open asks, an unregistered target the title shows runs.

`tests/unit/test_studio_project_explore.py` (the Projects fake app with a "Data blocks" tree): importing a Project
writes its profile with nothing fired and no App Model made, exploring again replaces it; the form shows the items
the app has now (not the cached ones) and preview/run validate against them; the app not running → the cached
items with a note; another Project open → the target's cached items; with neither app nor profile a chosen item
can't be checked (preview/run refuse it); a plain `GET .../form` never attaches, the live read is the X-Studio
`POST`; exploring while another Project is open writes nothing.

`tests/unit/test_studio_repair.py`: a Test run on the playground; no playground → 409 warning, then confirmed; an
Author's Test run on a real Project → 409 `real_project`, then confirmed, its failure into the Script chat; a
failed Test run → `repair` event, the Script chat's pending failure (step, expected, found) sent by an empty message,
the agent's fix needs a passing run before Publish, after which the chat's next revision is an ordinary draft; "Repair with agent" seeds a new chat; without an App Model 409.

`tests/unit/test_studio_promote.py`: a Project Script made general through a chat (proposal first, nothing changes;
after the OK the Script is general with the new Parameter and an empty Project path).

`tests/unit/test_studio_exchange.py`: two Studios on clean folders (the Author's and an Operator's PC, with an
injected `app_version`): export → import (409 `needs_app`, then `app_path`) → the published run gives the same step
results; chats only with `chats=1`; the manifest (version, scope, Parameters, Capabilities used, published revision);
the zip run with `py -m uiagent run-script`; another version is "not verified" until a run passes; a re-import never
touches Operator sets; a Project Script asks for and maps the Project path; a non-export or unsafe zip is refused.

`tests/unit/test_studio_jobs.py` (the fake app as `explore_backend`, the stub Agent as `explore_agent`, the fake
provider): a general Exploration returns an estimate and attaches, clicks and asks nothing before Start; then
progress events (one line each), the report on request, the App Model updated, a second Start refused; a cancelled
plan never runs; a chat's `uiagent-explore` block → a focused plan kept in the transcript, nothing clicked before
Start, the skip list's menu never fired and pruned, Triage asked with the Goal; a malformed block plans nothing.

`tests/unit/test_studio_research.py` (a fake `web_search`): adding a never-explored app with `research: true`
writes `online/` (index → topics → source notes with URL, date and short `unverified` facts, linked from the app
index; no page text, long facts clipped, non-http URLs dropped), then a Survey with no LLM; an app not asking for it
or whose App Model exists is not researched; a failing search still surveys and says so.

`tests/unit/test_studio_approvals.py`: Script chats start with the act and learn tools, app chats keep the default;
a chat's MCP environment (App Model folder, `ask`), the approval request reaching the chat as an event, the
decision through the API (header guard, unknown ids 404) letting the action run once; a chat on the playground
Project is `sandbox` only while the app shows it (another Project or the app not running → `ask`); a Script chat of a
playground Project Script inherits its Project; the brief has the agent explore a gap itself.

`tests/unit/test_studio_author.py`: the headless Author client against the HTTP API (fake provider + fake app): a
chat on the playground yields a draft the client shows (tool line, streamed text, `script`), an Approval round
trip, a failing Test run with expected/found put into the chat and sent on by `say ""`, the repair needing a
passing run before Publish, Publish and the Run view list; every command in JSON; a named address that does not
answer is said plainly, else the engine is started. A live smoke check
with the Copilot provider on Eclipse (read-only question) passed on 2026-12-15.

`tests/unit/test_engine.py` (real engine processes on a temp data folder): started by the first command and used by the
second, one for commands started together, stop asking while a window is open or the user started it, a taken port, a
stale record, a start failure. `test_command_app.py`, `test_command_settings.py`, `test_command_provider.py` (fake
CLIs): the commands against the HTTP API; `test_command_chat.py`, `test_command_script.py`, `test_command_params.py`,
`test_command_operator.py` (published runs, refusals, history, export into a clean Studio, background with a faked
desktop), `test_command_python.py`: the
whole Author flow with the fake provider and the fake app; `test_command_project.py`, `test_command_explore.py`,
`test_command_model.py`. `test_client.py`: files, event streams, a stream cut off. `test_parity.py`:
page routes against commands.

`tests/unit/test_studio_appmodel.py`: App Model export from one app and import into another through the
HTTP API (zip download with `X-App-Version`, header guard, the copy equals the original, a non-zip refused).
The merge rules themselves are tested in `test_explore_exchange.py`.

## Next steps

Direction and order (agent-authored Scripts proved without the browser, then Demonstrations):
[roadmap.md](roadmap.md).

The agreed target for Script authoring and running (roles, Projects, Script chats on disk, typed
Parameters, import/export) is [.scratch/script-authoring/spec.md](../.scratch/script-authoring/spec.md);
Done: Scripts are step lists with a runtime and generated Python (ticket 03); Script chats on disk with
agent drafts (04), revisions and Publish (05), typed Parameters and a validated form (06), named Parameter
files (07), running with preview, dangerous-step confirmation, start-or-attach and run history (08), the Run
view (09), condensed long chats (10), Projects (14), Test runs and repair (16), making a Project Script general (17), Project Exploration and live checklists (15), Exploration jobs (11), web research on adding an app (12), the agent
acting in a chat with knowledge writers and approvals (13). The items below are the earlier list.

1. **App Model MCP tools**: `ui_model` (index/area/card by name), so the agent stops grepping files.
2. **Script verification**: a Test run already runs in the playground Project (ticket 16); still open: setting
   the Script's `status` from its result instead of by hand.
3. Web research and Exploration jobs were tested with fakes only; a live run (claude CLI web search on a real
   app, a general Exploration from Studio on Eclipse) is still to be done by hand.
