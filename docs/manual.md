# The agent manual and the tests that keep it complete

Read this before adding or changing a route, a command, an option, an exit code or an MCP tool, or before changing the
structure of [AGENT_MANUAL.md](../AGENT_MANUAL.md). How the manual reaches the work PC: [release.md](release.md).

## What it is

`AGENT_MANUAL.md` is the man page shipped with `uiagent.exe` in every release. The agent on the work PC has the exe and this
file and nothing else, so the manual never points into the repo. It is the manual of the engine's HTTP API, the public
interface ([adr/0005](adr/0005-http-api-is-the-public-interface.md)), and also names every command and MCP tool. The
developer's side of the contract is [api.md](api.md). It changes in the same commit as the behaviour it describes.

## Its structure

The API comes first, the command line second (`test_manual.py` `API_FIRST` checks the order):

| Part | Holds |
|---|---|
| The opening (title, purpose) | What uiagent is for, and that the engine's API is its interface, before anything else |
| WHAT TO READ | One row per task: the routes or commands and the sections to read. Each named section must be a heading (or the start of one) |
| RULES FOR THE AGENT, HOW IT WORKS | How to work (a 409 is a question), the words, where the engine and the sessions sit |
| GET IT, CHECK THE VERSION | The download and `--version` |
| THE ENGINE | Finding it (`engine.json`) or starting it (`engine start`), a first session in four calls |
| THE CONTRACT | Requests, errors, the 409 questions and their fields, event streams, long operations; the helper `api` in PowerShell (`Invoke-RestMethod`) and Python (`urllib`) that every example calls; `client.py` and `Session` from source |
| API REFERENCE | Every route, by task (below) |
| WORKED EXAMPLE: NOTEPAD++ OVER HTTP | The whole flow in PowerShell through the API only: register, own settings, a session, a Script, Test run, publish, a published run; re-runnable, and safe beside the user's own copy. `tests/blackbox/test_example.py` runs its blocks as printed on the build (twice, the second time beside a stand-in user copy; A CHAT OVER HTTP after it with a fake `claude`), so an edit there must still run. The questions a step answers go into `$answers` only when the task itself answers them; `confirm` never does |
| MCP TOOLS | A table of every tool by purpose; their arguments stay in COMMAND REFERENCE, `call` |
| THE COMMAND LINE, SYNOPSIS, WORKED EXAMPLEs, COMMANDS | The commands as a convenience over the API, two complete runs with real output |
| COMMAND REFERENCE | The lookup: per group a section with first a paragraph on what the group is for, then its exit codes, then a code block with each command's usage, what it does and an example. `call` holds every MCP tool with its arguments |
| Topic sections (CALL, BACKGROUND, SELECTORS, SCRIPTS, EXPLORATION, COPILOT, RUN LOGS, LIMITATIONS, ENVIRONMENT …) | One topic each |

Each fact has one place in the manual; other sections name that section instead of repeating it. A ticket that adds a
command group adds its section to COMMAND REFERENCE in the same form, and a row to WHAT TO READ when it opens a new task.

## The API reference

One `### ` section per task (the engine and settings, apps, sessions, reads, long operations, Script files, step-list
Scripts, Parameters and runs, Python Scripts, Projects, chats, Exploration, providers). A section opens with a paragraph on
what its routes are for (and which command group uses them), may carry bullets that hold for all its routes, then a code
block. In the block each route is a line at the margin, then indented lines:

```
POST /api/apps/APP/scripts/SCRIPT/sets   {scope, name, values?, default?, by?}
    What it does and answers, its questions (409) and refusals, its events when it streams.
    api POST /api/apps/notepad/scripts/new-tab/sets @{scope = "operator"; name = "Bench"}
```

- `METHOD /api/path`, a query after `?`, then the body's fields (`?` = optional). Values in the path are in CAPITALS
  (`APP`, `SCRIPT`, `RUN`, `NAME`); `routes.documented_path` reads each as `{}`, and a named provider (`copilot`) too.
- The example calls the helper `api` from THE CONTRACT with a concrete path that fits the route; quote a path with a query.
  `routes.api_reference` parses the section, `routes.reference_problems` checks the form.

## The tests

`tests/unit/test_manual.py` reads the parsers and the MCP server's tool list when it runs, so a new command, option or tool
fails it until the manual names it. It checks:

- the order of the parts (`order_problems`), the helper in both languages in THE CONTRACT, and the API REFERENCE's form:
  each route once, with what it does and an example of itself, each section with its purpose first (`reference_problems`);
- every command and subcommand of `uiagent/__main__.py`, the groups in `uiagent/commands/`, `test`, `report`, `mcp-config`,
  `background` and `author` has a COMMAND REFERENCE entry whose usage names exactly its long options, a sentence on what it
  does and an example that the parsers accept (`_accepted`, `reference`, `problems`);
- each section of the command reference opens with its purpose and has exit codes;
- every tool of `mcp_server.TOOLS` is named in MCP TOOLS and has a `call` entry naming each of its arguments
  (`mcp_problems`);
- the opening, WHAT TO READ and its headings, no pointer into the repo, the example Scripts are valid, and the lowest input
  policy is shown as `no-input`.

`tests/unit/test_api_reference.py` checks that the reference is complete: every route the page calls and every path word
and method the engine's dispatch compares with is documented, and every documented route uses only words and methods the
dispatch knows ([api.md](api.md#tests)). `tests/blackbox/test_coverage.py` checks that every documented route has a
black-box test ([blackbox-tests.md](blackbox-tests.md)).

The exceptions of the command checks are named in `test_manual.py`, each with its reason: `SHARED` (`--json`, `--url`,
said once at the start of the command reference), `CALL` (`--args`, `--session`, `--background`, said once in `call`),
`INTERNAL` (`session serve`, the session's own process) and `HIDDEN` (options hidden from `--help`; today `studio --auto`,
which only the engine uses). An option hidden from `--help` that is not in `HIDDEN` fails (`hidden_problems`). Each check
has a test that must fail on a made-up gap.

The tests can't tell whether the prose is right. The black-box suite and the release tests run the exe as the manual says.
