# uiagent Studio

Read this when you work on `uiagent/studio/` or `uiagent/script.py`, or need to know how the GUI reaches
an LLM. Why it is built this way: [adr/0002-studio-local-pwa-over-cli-providers.md](adr/0002-studio-local-pwa-over-cli-providers.md).
Terms (App Model, Capability, Script …): [GLOSSARY.md](../GLOSSARY.md).

## What it is

A desktop app for people, on top of everything else in uiagent. It looks like a chat app: one main area
and one sidebar (right by default; Settings moves it left; it can be hidden). Labels use the glossary terms.

The sidebar, top to bottom: the **App switcher** (register the program to automate: executable, process,
window title, an optional docs folder, its App Model folder), **New chat**, **App Model**, then **Scripts**
grouped by area (its **+** is "New script"), then the app's own **Chats** (a Script's chats are not listed
here; they sit behind its **Chats** button), then the providers' sign-in state and Settings.

The main area shows one of:

1. **Chat**: talk to GitHub Copilot or Claude about the app. The header picks provider and model. The
   agent's working folder is the App Model and the uiagent MCP server is attached. The composer's
   **Tools** menu picks which uiagent tools this chat may use (see [Tools](#tools-per-chat)). When asked
   to automate something the agent answers with a **Script** (a step list in a `uiagent-script` block),
   which Studio saves as a draft at once; the chat shows it folded ("Script draft: …", JSON on click) with
   **Open the Script**. "New script" opens such a chat directly ([Script chats](#script-chats)). A new chat
   starts centred with suggestions, like ChatGPT; each chat keeps its own provider, model and tools, and
   tool calls stay collapsed until clicked.
2. **Script** (a step list, [Scripts](#scripts)): the plain-language steps and **Run**, nothing else.
   **Values** opens the typed Parameter form and its named Parameter files ([Parameters](#parameters)),
   **Chats** the Script's chats (open one, or start a new chat about it), **Revisions** its saved versions
   (compare with the current draft, roll back, Publish; [Revisions](#revisions-and-publish)), **Runs** this
   PC's past runs, **Show code** the generated Python. Run is disabled while the values are invalid; pressing
   it shows the preview and, for dangerous steps, asks for a confirmation ([Running](#running)).
   A run shows one progress line ("Step 3 of 7: …", then "Passed" or "Failed at step 4: …"); a click on it
   lists each step, a failed one with what was expected and what was found.
   An older hand-written **Python Script** opens in the code editor instead: Parameter file values, Run
   with the `::step` list and console, Save, Delete, status, and a "Command" button.
3. **App Model**: counts (States, described, verified Capabilities, Frontier left, pruned by Triage), the
   Knowledge status bar, and a reader (app index → area guides → Capabilities → Screen cards), plus the
   **Explore** dialog (Survey / Goal / Practice). Explore returns 501 until the Exploration backend is
   wired in (see [Next steps](#next-steps)). Its header also has **Export** (the whole App Model as one
   zip with the app version, `GET .../model/export`) and **Import…** (a zip merged in, the higher
   Knowledge status per item wins, `POST .../model/import`); the format and merge rules are in
   [app-model/exchange.md](app-model/exchange.md).
4. **Run view** (for Operators; app menu → "Run view", or `#run`): the sidebar lists only published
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
| `uiagent/studio/chats.py` | Chat store: `create`, `get`, `save`, `patch`, `delete`, `list_chats` (the app's or one Script's), `attach` / `detach_all` (move under a Script and back), `add_event` (provider event → transcript), `history`, `condense`, `extract_script`, `SUMMARY_SYSTEM` |
| `uiagent/studio/scripts.py` | Script store: `list_scripts`, `get`, `save` (create when no id; always a new revision), `delete`, `values`, `save_values`, `code`, `revisions`, `revision`, `compare`, `rollback`, `publish`, `published`; Parameter files `sets`, `save_set`, `delete_set`, `set_values`; `local_dir` (this PC's data about a Script) |
| `uiagent/studio/runs.py` | Run controller: `form`, `resolve` (measured options, required), `prepare` (values, errors, preview, `danger`), `start_or_attach`, `launch`, `Recorder`, `list_runs`, `get_run` |
| `uiagent/studio/providers.py` | The two CLI conversations and their event mapping; the tool list (`all_tools`: read or act, from `mcp_server.TOOLS`; `READ_TOOLS`) and the CLI flags that enforce a chat's tools; `status`, `login`, `login_with_token`, `logout` |
| `uiagent/studio/store.py` | Studio state, App Model reading (`model_summary`, `read_page`), Script and Parameter file CRUD, `pick`, `system_prompt(app, tools)` |
| `uiagent/studio/static/` | The UI. `app.js`: state `S`, one render function per region (`renderSidebar`, `renderChatView`/`renderComposer`, `renderStepsView` (step-list Script, with its Values (`valuesHtml`/`fieldHtml`, `openSetMenu`), Chats, Revisions and Runs panels, `openRunConfirm` (preview), `runSteps`) / `renderScriptView` (Python Script), `renderModel`, `renderRunSidebar` (Run view, `S.mode`)), chats loaded from and saved by the server; `md.js`: escaping Markdown renderer |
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
  marked `read` (in `READ_TOOLS`: `ui_windows`, `ui_snapshot`, `ui_find`, `ui_map`, `ui_capability` …) or
  `act` (`ui_act`, `ui_batch`, `ui_goto`, `ui_explore` …);
- presets None / Read only / Read and act, or one checkbox per tool. "Use for new chats" saves the set
  as `settings.tools` (default: Read only);
- enforced by the CLI, not by the prompt. Claude: `--allowedTools` lists `Read,Glob,Grep` plus the chosen
  `mcp__uiagent__<tool>`, `--disallowedTools` the rest. Copilot: `--allow-tool uiagent(<tool>)` or
  `--deny-tool uiagent(<tool>)` for every tool (deny wins), and the ACP permission handler answers the
  same way. `system_prompt(app, tools)` tells the agent which tools it has.

A refused call shows as a tool row "not allowed in this chat". Changing a chat's model, tools or the
Copilot host starts a new CLI conversation for it (the flags differ); Studio then sends the chat's history
from disk with the next message, so the chat goes on.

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
(`POST .../script/run`), parsing `::step` lines. The agent no longer writes this format; a Python block
in an old chat still offers "Save as Script".

### Parameters

The Author names the values that change; the agent records exactly those (the brief says so, and that a
Parameter asked for later is added by sending the whole Script again: a new revision). A Parameter is
`{name, label, kind, default, required?, options?, target, screen, group?}`:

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
- **Options measured by Exploration win** (`runs.resolve`): for a choice/checklist, the field the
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
   attach once it is up (the app's `start_timeout`, default 60 s). The stream then begins with `status`
   ("Started …").
3. The step events stream; `done` carries `run`, the id of the record written on this PC
   (`<local_dir>/runs/<id>.json`: when, revision, published, set, values, `started_app`, per-step results
   with expected/found, `ok`, `failed_step`, `error`). A run that could not start is recorded too.

`POST .../preview` is step 1 without running: `{ok, errors, values, steps: [{text, danger?}], danger}`, from
the step list only (no LLM). In the UI, Run opens it as a confirmation: the steps with the values filled in,
dangerous ones marked, and a tick box that must be checked before Run is enabled; Cancel runs nothing.
**Runs** lists this PC's runs (`GET .../runs`, newest first; a click shows one with its steps, `GET
.../runs/<id>`); "Run again with these values" opens the same confirmation with that run's values.

### Run view

The Operator's view (`S.mode = "run"`, `#run`): `GET /api/apps/<id>/published` lists only Scripts with a
publish pointer, and everything the view asks for passes `published` (`GET .../form?published=1`, preview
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
  one line per Parameter, the plain-language steps) with `op` `" "`, `-` or `+`.
- **Roll back** (`POST .../rollback {revision}`): saves that revision's content again as the newest revision,
  so nothing is lost.
- **Publish** (`POST .../publish {revision?}`, default the current draft) writes the pointer
  `scripts/<id>/published.json` (`{revision, at}`). `GET .../published` is that revision: what Operators will
  run (ticket 09). Later drafts don't move it. `published` / `revision` are in the Script and list responses.

On the Script page all of this is behind **Revisions**.

## Script chats

Chats are saved by the server (`studio/chats.py`), not in the browser. A chat not about a Script lives in
`<App Model>/chats/<cid>.json`; a Script chat in `scripts/<id>/chats/<cid>.json`, and a Script can have
several. The file holds the config (`provider`, `model`, `tools`, `title`, `script`) and the whole transcript:
`messages` (user `{text}`, assistant `{parts: text | thought | tool {name, input, status, output} | error,
stats, script?}`), plus `summary` once the chat was condensed.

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

## State on disk

| Path | Content |
|---|---|
| `%LOCALAPPDATA%\uiagent\studio\apps.json` (`UIAGENT_STUDIO_DIR`) | registered apps |
| `%LOCALAPPDATA%\uiagent\studio\settings.json` | default provider and model, Copilot host, tools for new chats, sidebar side, `chat_context_chars` (when chats are condensed) |
| `<App Model>/scripts/<id>/script.json` | a Script (step list, the current draft) (`studio/scripts.py`) |
| `<App Model>/scripts/<id>/sets/<key>.json`, `sets.json` | its Author Parameter files `{name, values}` and the Author's default `{default: key}` |
| `%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\sets\`, `sets.json` | this PC's Operator Parameter files and the PC's default `{default: "<scope>/<key>"}` (never touched by a republish or import) |
| `%LOCALAPPDATA%\uiagent\studio\scripts\<app>\<id>\runs\<id>.json` | this PC's run records (`studio/runs.py`) |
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

`tests/unit/test_studio_appmodel.py`: App Model export from one app and import into another through the
HTTP API (zip download with `X-App-Version`, header guard, the copy equals the original, a non-zip refused).
The merge rules themselves are tested in `test_explore_exchange.py`.

## Next steps

The agreed target for Script authoring and running (roles, Projects, Script chats on disk, typed
Parameters, import/export) is [.scratch/script-authoring/spec.md](../.scratch/script-authoring/spec.md);
Done: Scripts are step lists with a runtime and generated Python (ticket 03); Script chats on disk with
agent drafts (04), revisions and Publish (05), typed Parameters and a validated form (06), named Parameter
files (07), running with preview, dangerous-step confirmation, start-or-attach and run history (08), the Run
view (09), condensed long chats (10). The items below are the earlier list.

1. **Wire Explore** to `uiagent.explore.explore()` in a background thread, streaming the run report;
   needs a Backend for the app's pid and the real Agent (ticket 12).
2. **App Model MCP tools** (ticket 11): `ui_model` (index/area/card by name) and `ui_capability`
   (lookup + verified status), so the agent stops grepping files and Script authoring becomes "compose
   Capabilities, explore the gap".
3. **Script verification**: "Verify in Sandbox" runs the Script in the app's Sandbox and sets `status` from
   the result instead of by hand.
4. Interactive permission prompts (approve one act call from the chat) on top of the per-chat tool set.
