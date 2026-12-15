# AGENTS.md — uiagent

Instructions for AI coding agents working on uiagent. `CLAUDE.md` imports this file.
[README.md](README.md) is the user-facing manual (install, tools, selectors, recipes).

uiagent is a Python MCP server that lets an LLM agent drive Windows desktop apps through the
**UI Automation (UIA) tree**. It finds controls by role, name, AutomationId or label. It does not
use screenshots or screen coordinates, and by default it never touches the mouse, keyboard or focus.
It is built on pywinauto.

## Read only the guide your task needs

| Task | Read |
|---|---|
| What uiagent is for and what comes next (agent-authored Scripts now, Demonstrations later) | [docs/roadmap.md](docs/roadmap.md) |
| Understand how a request flows: agent → MCP → Session → UIA → app, and back | [docs/workflow.md](docs/workflow.md) |
| The GUI map ("button tree"): learned screens, `ui_map` / `ui_explore` / `ui_goto` / `ui_park` | [docs/gui-map.md](docs/gui-map.md) |
| Blocking points, limits, open risks; what to check before relying on uiagent | [docs/limitations.md](docs/limitations.md) |
| What the design bets on, with the evidence | [ASSUMPTIONS.md](ASSUMPTIONS.md) |
| Selector grammar, tool list, recipe format, input policy | [README.md](README.md) |
| Exploration and the App Model: what a run does, entry point, layout on disk, test map; routes to the focused guides (Survey and safety, Describe, Practice and Sandboxes, authoring tools, the real agent, real apps and Backends, App Model export/import, online research and the knowledge writer tools) | [docs/app-model.md](docs/app-model.md) |
| Working on Exploration or the App Model: the terms (State, Episode, Frontier, Capability …) | [GLOSSARY.md](GLOSSARY.md) |
| Why the App Model is built the way it is (layout, Agent and Backend seams, safety modes), and why a Script is a step list | [docs/adr/](docs/adr/) |
| The agreed design for Script authoring and running (Author/Operator, Projects, Script chats, typed Parameters, import/export) | [.scratch/script-authoring/spec.md](.scratch/script-authoring/spec.md) |
| Testing headlessly on a PC whose data must stay there (`uiagent test`, `report`, `mcp-config`), the sanitized run log and what it hides, the failure report, the test loop with Copilot at work and Claude at home (both prompts: `docs/prompts/copilot-test.md`, `claude-fix.md`), the agent's run notes (`ui_log`) | [docs/headless.md](docs/headless.md) |
| Writing or running Scripts for one app (the Script workspace: `workspace/`, its helpers, the `add-script` skill in `.claude/skills/`) | [workspace/AGENTS.md](workspace/AGENTS.md) |
| The Studio GUI: chat with Copilot/Claude and per-chat tools, sign-in (enterprise), Scripts, typed Parameters and named Parameter files, running (preview, dangerous-step confirmation, start-or-attach, run history), the Run view for Operators, Script chats on disk (agent drafts, resume, condensing), revisions and Publish, Projects (Run on this Project, another Project open, Project Exploration and live checklists), Test runs and repair, Script export/import (`run-script`), the App Model view (and its Export/Import), Exploration jobs and web research, the agent acting in a chat (safety mode, approvals), its HTTP API, and driving it headlessly (the Author client, no browser) | [docs/studio.md](docs/studio.md) |

## File map

| File | Owns |
|---|---|
| `uiagent/mcp_server.py` | MCP stdio JSON-RPC server, no SDK. `INSTRUCTIONS` (the guidance the model gets), `TOOLS` (schemas), `Server.call` (tool → Session method; `ui_capability` / `ui_learn` → `uiagent.explore`; `ui_note_*` → `explore/knowledge.py`), `Server._guard` (a Studio chat's safety gate on `ui_act`/`ui_batch`/`ui_recipe_run` and on every `ui_goto`/`ui_learn`, recipes kept inside the App Model); the sanitized run log (`runlog.py`), on by default (`default_log`, `UIAGENT_LOG=off`): each tool call, the screen at a failed call, and the agent's own notes and verdict from `ui_log` |
| `uiagent/session.py` | `Session`, the agent-facing API: attach, snapshot, resolve, `act`, change `diff`, verify, record. Also the GUI-map hooks (`_learn_screens`, `_after_action`), `goto`, `explore`, `batch`, `park`. `RefRegistry`: refs that survive across snapshots |
| `uiagent/snapshot.py` | Captures the UIA tree in one cross-process CacheRequest per window and returns `Node`s |
| `uiagent/_uia.py` | CacheRequest setup and UIA constant tables, on top of pywinauto's COM bootstrap |
| `uiagent/model.py` | Pure-Python `Node`, compact `render`, label inference, `stable_selector`. No COM, so unit-testable |
| `uiagent/selector.py` | Selector parser and matcher (`window "X" >> button "OK"`, `edit[label="…"]`, pseudos) |
| `uiagent/actions.py` | Per-control actions: tries the UIA pattern first, falls back by input policy (`headless` < `keyboard` < `mouse`); `check_cap`: this PC's highest policy (`UIAGENT_MAX_POLICY`); `PolicyRefused`: refused by the policy or cap before touching the app |
| `uiagent/nativemenu.py` | Headless Win32 menu bars: reads the HMENU, fires items by posting `WM_COMMAND` |
| `uiagent/contextmenu.py` | Headless right-click menus: `choose(node, path)` opens the control's context menu by window message (`WM_CONTEXTMENU`, else the Apps key to the focus window), fires a native `#32768` popup through its HMENU + `WM_COMMAND`, other menus (Office) through UIA. The `context_menu` action and Script step |
| `uiagent/keymsg.py` | Headless typing: `type_into(node, text)` / `keys_into(node, spec)` select the control through UIA and post the keystrokes as `WM_CHAR` / `WM_KEYDOWN` to its window (else its nearest ancestor's), a pause after each key, no chords. The `type`/`keys` actions under `headless` and the `type`/`keys` Script steps (for controls that ignore ValuePattern writes: Excel cells, file dialogs) |
| `uiagent/guimap.py` | `GuiMap`: per-app JSON of screens, controls, transitions and the menu tree. BFS `path_to` |
| `uiagent/recipe.py` | Recipe JSON: load, validate, `${param}` substitution, `run` (also used by `Session.batch`) |
| `uiagent/inputs.py` | Physical keyboard/mouse through pywinauto (only under `keyboard`/`mouse` policy) |
| `uiagent/capture.py` | Last-resort screenshot through PrintWindow, PNG via zlib |
| `uiagent/__main__.py` | CLI (no arguments = `studio`): `mcp`, `studio`, `windows`, `snapshot`, `find`, `menu`, `run`, `run-script` (an exported Script zip), `run-py` (a Python Script file; how the exe runs them), `author` (the headless Author client), `test` / `report` / `mcp-config` (headless.py) |
| `uiagent/headless.py` | Headless test runs, no Studio: `uiagent test` (one Script, start-or-attach, sanitized log, failure report on failure, exit 0/1/2), `uiagent report` (a log's report + self-check), `uiagent mcp-config` (Copilot CLI MCP entry with the log on), `default_log_dir` / `log_target` (where logs go) |
| `uiagent/runlog.py` | The sanitized run log: `Sanitizer` (paths, user/host names, IPs, IDs, redact-file terms; strict mode hides UI text but keeps command labels), `RunLog` (JSONL, `UIAGENT_LOG`, `OFF` values), `screen_of` (controls at a failure), `report` (the Markdown failure report: a Script step, a launch error, or an agent's verdict and notes), `leaks` (self-check). Used by the MCP server (`mcp.call` per tool call, `agent.*` from `ui_log`), `script.run(diagnose=True)` and `script.step` |
| `uiagent/frozen.py` | Source vs one exe: `FROZEN`, `self_command` (`python -m uiagent …` or `uiagent.exe …`), `python_command` (a Script file, through `run-py` when frozen). Every place uiagent starts itself goes through it |
| `build-exe.ps1` | Builds `dist\uiagent.exe` (PyInstaller `--onefile`, in `.build-venv`, never a uiagent dependency) with Studio's static files, the sample and a prebuilt `bridge.exe` |
| `uiagent/explore/__init__.py` | `explore()`: the Exploration entry point (backend, agent, budget, App Model folder, profile, Goal) |
| `uiagent/explore/agent.py` | The injected `Agent` protocol (seed, triage, describe, propose/fix capability), answer validators, `AgentError` |
| `uiagent/explore/appmodel.py` | `AppModel`: the stores (`graph.json`, `knowledge.json`, `capabilities/`), `apply_describe`, and the Markdown tree rendered from them |
| `uiagent/explore/backend.py` | `Backend` protocol, `PywinautoBackend`, pure tree helpers (`fingerprint`, `title_key`, `label_of`, `own_controls`, `flatten`), `exe_version` / `file_version` (the app version) |
| `uiagent/explore/exchange.py` | App Model export to one zip (manifest with the app version) and import merged by Knowledge status (`export_model`, `import_model`), zip path guard |
| `uiagent/explore/bridge.py` | `BridgeBackend`: the Backend on the managed UIA client through `uia_bridge/bridge.exe` (A9 workaround); builds it on first use |
| `uiagent/explore/uia_bridge/` | `bridge.cs` (C# 5, stdin/stdout JSON) and `build.ps1` (csc.exe from .NET Framework 4). `bridge.exe` is built, not committed |
| `uiagent/explore/lookup.py` | `lookup()` (verified Capability or nearest area) and `fill_gap()` (scoped Exploration + Practice) |
| `uiagent/explore/config.py` | `make_backend(pid)` / `make_agent()` from `UIAGENT_BACKEND` / `UIAGENT_AGENT` |
| `uiagent/explore/llm.py` | `LlmAgent`: the real Agent (prompts, JSON parse + validate + one retry, tokens); `HttpTransport` (urllib, Messages API), `CliTransport` (`claude -p`); `agent_from_env` |
| `uiagent/explore/practice.py` | `practice()`: propose → Sandbox reset → `Runner` → postcondition → verified Capability, fix loop. `CommandSandbox`, `WorkspaceSandbox` (restart the app on a fresh template workspace), `make_sandbox`, `PracticeRefused` |
| `uiagent/explore/probe.py` | `Probe`: Required-field probe; measures required/accepted/rejected per form field, never presses a gate |
| `uiagent/explore/online.py` | Online research in the App Model: the `online` store in knowledge.json (topics, source notes with URL/date/short facts, all `unverified`), `add` (clips, drops page text), rendering of `online/` (index → topics → sources) |
| `uiagent/explore/research.py` | `research()`: web research about an app through the provider CLI's web search (`cli_search`: `claude -p` with WebSearch/WebFetch, else `copilot -p`), injectable `web_search` |
| `uiagent/explore/knowledge.py` | Knowledge writers behind the `ui_note_*` tools: Screen cards, Capabilities (`described`), online notes, Project profiles (`projects/<p>/profile.json` → `profile.md`) |
| `uiagent/explore/project_explore.py` | Read-only Project Exploration: `ReadOnly` (a Backend that refuses every action), `explore_project` (the open Project's lists → its Project profile), `read_items` (a list's items now, for live Parameter options) |
| `uiagent/explore/gate.py` | Safety rails for an agent acting in a chat: `Gate` (`sandbox` / `ask`), what changes state, approval requests on disk (`requests`, `decide`) |
| `uiagent/explore/seed.py` | `seed()`: docs → app index (purpose, areas, terms, Goals), all `unverified`; merges without touching observed items |
| `uiagent/explore/crawler.py` | `Crawler` (Survey): Frontier order, Goal + Triage pruning, reach/act/observe/settle, safety rails, Episodes and Describe. `Budget` |
| `uiagent/script.py` | Script runtime (ADR 0003): `normalize` a step list, `say`/`steps_text` (plain-language steps), typed Parameters (`coerce`, `problems` = validation, `concrete` = the steps with values filled in and `each` steps repeated), `run` (on a Backend through the Practice `Runner`, yields step events ok/fail with expected vs found), `AppNotRunning`, `generate` (the Python for "Show code"/export, which calls `main`), `backend_for`. Also the helpers of hand-written Python Scripts: `header`/`with_header`, `params` (defaults < Parameter file < env < `--param`), `step` |
| `uiagent/studio/server.py` | Studio: stdlib HTTP server + SSE, API routes (docstring), warm CLI conversation per chat (injectable `conversation_factory`), a chat turn (history on resume, Script draft from the answer, condensing), `open_window` |
| `uiagent/studio/author.py` | Studio: the headless Author client (`py -m uiagent author new` / `say` / `approve` / `deny` / `script` / `test-run` / `publish`): drives a running Studio through the page's HTTP routes, one turn per call, remembering the chat in `author.json` |
| `uiagent/studio/providers.py` | Studio: `CopilotConversation` (`copilot --acp`), `ClaudeConversation` (`claude -p` stream-json), the uiagent tool list and the CLI flags enforcing a chat's tools, sign-in status/login |
| `uiagent/studio/scripts.py` | Studio: the Script store, step-list Scripts on disk (`scripts/<id>/script.json`, `revisions/`, `published.json`, Author Parameter files `sets/`): list, get, save (= a new revision), delete, values, generated code, revisions, compare, rollback, publish; named Parameter files of both scopes (`sets`, `save_set`, `delete_set`, `set_values`) and `local_dir` (this PC's Operator sets and run records, under the Studio folder) |
| `uiagent/studio/runs.py` | Studio: the Run controller: the Parameter `form` (options measured by Exploration, required from the probe), `prepare` (values, validation errors, preview, dangerous steps from the App Model's Screen cards), `start_or_attach` (start the app from its path, or its URI such as `ms-settings:` through the shell), run records on this PC (`Recorder`, `list_runs`, `get_run`) |
| `uiagent/studio/projects.py` | Studio: Projects per app (registry on this PC, the playground = Sandbox), Script scope (general / a Project's) and the marked Project Parameter, "Recently used here", a run's target Project (also a path typed into the Project Parameter) opened in the app: started on it by the profile's `open_project` command (or a `new_instance` for apps whose Projects are document folders; the instance Studio started is remembered by pid + start time and counts as showing the Project: `note_started` / `started_on`), else the App Model's open-Project Capability; another or unknown Project open asks; restart fallback |
| `uiagent/studio/exchange.py` | Studio: Script export to one zip (published revision, manifest with app + version + scope + Parameters + Capabilities used, Author sets, generated Python, chats on request), import (asks for the app / Project path, never touches Operator sets, "not verified on this version"), `run_zip` for `run-script` |
| `uiagent/studio/projectprofile.py` | Studio: the Project Exploration job started on import (`projects/<pid>/explore`, `/profile`), live options of choice/checklist Parameters with a `source` (read from the running app, else the cached Project profile with a note) for the form, preview and run |
| `uiagent/studio/repair.py` | Studio: Test runs (playground, else a warning), a failed run handed to a Script chat ("Repair with agent", needs the App Model), a repaired Script needs a passing run before Publish |
| `uiagent/studio/jobs.py` | Studio: background jobs: Exploration plans with an estimate (run only after the OK), focused plans from a chat's `uiagent-explore` block, web research + Survey of a newly added app, progress events (one line), reports |
| `uiagent/studio/approvals.py` | Studio: a chat's safety mode (`sandbox` only while the app shows the chat's playground Project, else `ask`), its MCP environment (pinned to the playground instance's pid when Studio started it), `open_playground` (a playground chat starts the app there when it isn't running), approval requests shown in the chat and the user's answer |
| `uiagent/studio/chats.py` | Studio: the chat store, chats on disk with their full transcript (`chats/`, `scripts/<id>/chats/`); `history` (what a fresh provider conversation gets), `condense` (summary of older turns), `extract_script` (the agent's fenced `uiagent-script` block) |
| `uiagent/studio/store.py` | Studio: apps/settings JSON (the one docs folder of all apps: `docs_root`, each app's `docs_dir` = `<docs_root>/<id>`; `find_programs`: a program on this PC by name for "Add an app"; an app's Executable may be a URI: `is_uri`, `start_uri`; atomic writes, `WRITE_LOCK` / `locked` for read-modify-write), App Model summary and pages, Python Script files and Parameter files (and the one-time move of a pre-rename `flows/` folder to `scripts/`), native pickers, the agent's `system_prompt` (writes step-list Scripts, `SCRIPT_EXAMPLE`) |
| `uiagent/studio/static/` | Studio UI (PWA, vanilla JS): `app.js`, `md.js` (escaping Markdown), `app.css`, `sw.js`, manifest |
| `uiagent/studio/sample/eclipse/` | Sample App Model for the "Load sample" button (from the verified Eclipse recipes) |
| `recipes/*.json` | Example recipes (WinForms demo app, Eclipse) |
| `profiles/*.json` | Exploration profiles per app (deny/allow, extra menu entries, inputs, Sandbox): `eclipse.json` |
| `workspace/` | The Script workspace: apps, their Scripts and documentation, helper scripts. Own map: [workspace/AGENTS.md](workspace/AGENTS.md) |
| `.claude/skills/add-script/` | Skill: make, test and register a Script for an app in `workspace/` |
| `tests/unit/` | Pure logic and the MCP protocol on fake trees (`fakes.py`). No GUI. Core: `test_selector.py` (selector grammar and matching), `test_model.py` (`Node` rendering: compact lines, passwords hidden, clipping, offscreen), `test_refs_diff.py` (refs stable across snapshots, change `diff`), `test_mcp.py` (JSON-RPC handshake, tool schemas, results as content), `test_recipe.py` (recipe validation, `${param}`, stop at the first failure), `test_guimap.py` (GUI map: controls, learned paths, a broken map file is not fatal), `test_misc.py` (key specs, send_keys escaping, menu text matching). Exploration, one file per stage: `test_explore_survey.py` (menus → graph + routing index, no agent), `test_explore_seed.py` (docs → unverified index), `test_explore_triage.py` (Goal-directed pruning), `test_explore_describe.py` (one Describe per Episode → Screen cards), `test_explore_probe.py` (required-field probe), `test_explore_practice.py` (Capabilities verified in a Sandbox), `test_explore_lookup.py` (Capability lookup, gap filling), `test_explore_llm.py` (`LlmAgent` on a fake transport). `fakeapp.py`: scripted fake app behind the Exploration Backend; `stubagent.py`: canned Agent answers; `test_explore_*.py` test at the `explore()` seam; `test_explore_exchange.py`: App Model export/import and merge; `test_studio_appmodel.py`: its Studio routes; `test_studio.py`: Studio store, HTTP API and provider event mapping; `test_studio_scripts.py`: step-list Scripts through the HTTP API on `scriptapp.py` (the fake app they run on), and their generated Python run as a subprocess; `test_studio_chats.py`: Script chats, drafts, revisions/publish and condensation through the HTTP API with `fakeprovider.py` (canned agent turns, records what was sent); `test_studio_params.py`: typed Parameters, validation, measured options and named Parameter files; `test_studio_runs.py`: start-or-attach, preview, dangerous-step confirmation, run history and the Run view; `test_studio_projects.py`: Projects, Run on this Project, another Project open; `test_studio_project_explore.py`: Project Exploration on import and live checklists; `test_studio_repair.py`: Test runs and repair; `test_studio_promote.py`: a Project Script made general; `test_studio_exchange.py`: Script export/import between two clean Studios and `run-script`; `test_studio_jobs.py`: Exploration jobs (estimate, OK, progress, focused plan from a chat); `test_studio_research.py`: web research + Survey on adding an app (fake web search); `test_studio_approvals.py`: Script chats' tools, safety mode, approvals; `test_studio_author.py`: the headless Author client against the HTTP API; `test_explore_knowledge.py`: the `ui_note_*` tools and the safety gate; `test_explore_online.py`: online research merged on import; `test_contextmenu.py`: context menus (native popup, UIA menu, nothing opens, keyboard only when allowed, the Script step, the safety gate); `test_actions_legacy.py`: the LegacyIAccessible fallback of set_value/click on pywinauto 0.6.9 (fake wrapper); `test_script_flicker.py`: a Script step waits out a moment when the app shows no window or its tree can't be read; `test_session_after_read.py`: `ui_act` waits out an unreadable tree right after an action that ran (never reports it failed); `test_keymsg.py`: headless typing by posted window messages and the `type`/`keys` Script steps (fake Win32); `test_policy_cap.py`: `UIAGENT_MAX_POLICY` refuses `ui_policy` and actions above it; `test_runlog.py`: the sanitizer, the failure report and self-check, `uiagent test` on the fake Script app (pass, fail, missing), the MCP call log, the agent's `ui_log` notes and verdict in the report, the MCP server logging by default and `UIAGENT_LOG=off`, `mcp-config` |
| `tests/integration/` | Real apps: `test_demo_app.py` (WinForms fixture in `tests/fixtures/demo_app.ps1`), `test_eclipse.py` (`UIAGENT_ECLIPSE`), `test_explore_eclipse.py` (Exploration through the bridge, `UIAGENT_EXPLORE=1`), `test_excel.py` (`UIAGENT_EXCEL=1`: the Excel table-and-sort Script twice from a fresh start, then the UIA-tree oracle and the saved file; `UIAGENT_EXCEL_SCRIPT` reruns another Script, e.g. a Studio-published one), `test_eclipse_authored.py` (`UIAGENT_ECLIPSE_AUTHORED=1`: the agent-authored Eclipse Scripts in `workspace/apps/eclipse/`, published by Copilot and Claude chats, each rerun on a fresh Sandbox Eclipse, then the read-only oracle: UIA tree + files; the oracle also runs alone: `py tests/integration/test_eclipse_authored.py <workspace>`), `test_excel_authored.py` (`UIAGENT_EXCEL_AUTHORED=1`: the agent-authored Excel Script in `workspace/apps/excel/scripts/`, published by a Claude chat, rerun on a new Excel, then the read-only oracle: UIA tree + the saved file; the oracle also runs alone: `py tests/integration/test_excel_authored.py <pid> <file>`) |

## Run and test

```powershell
py -m uiagent mcp                                   # MCP server on stdio
py -m uiagent studio                                # desktop GUI on 127.0.0.1:8770 (docs/studio.md)
py -m uiagent test <app>/<script> --start --strict  # headless run, sanitized log + failure report (docs/headless.md)
py -m pytest tests/unit                             # no GUI needed (the handshake test lists real windows)
py -m pytest tests/integration/test_demo_app.py     # needs an interactive desktop
.\build-exe.ps1                                     # one exe: dist\uiagent.exe (same subcommands)
```

## Rules

- Headless by default. A new action tries a UIA pattern or window message first. Physical input
  only runs when the policy allows it, and the result must name the method used.
- The only dependency is pywinauto. Don't add packages (corporate PCs block installs). That is
  also why the MCP server has no SDK.
- Code that starts uiagent or a Python Script as a child process uses `uiagent/frozen.py`, never
  `sys.executable -m uiagent` directly: the exe has no Python. Data files read next to the code
  must also be added with `--add-data` in `build-exe.ps1`.
- The GUI map is an optimisation. It must never make an action fail (catch `OSError` and continue).
- Tool descriptions and `INSTRUCTIONS` in `mcp_server.py` are what the model reads. When behaviour
  changes, update them and README's tool table in the same change.
- When you add, rename or remove a file, update the file map above. When behaviour changes, update
  the guide that owns it ([docs/](docs)) and the matching entry in ASSUMPTIONS.md.
