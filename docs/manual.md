# The agent manual and the test that keeps it complete

Read this before adding or changing a command, an option, an exit code or an MCP tool, or before changing the structure of
[AGENT_MANUAL.md](../AGENT_MANUAL.md). How the manual reaches the work PC: [release.md](release.md).

## What it is

`AGENT_MANUAL.md` is the man page shipped with `uiagent.exe` in every release. The agent on the work PC has the exe and this
file and nothing else, so the manual never points into the repo, and it names every function of the headless interfaces: the
engine's HTTP API (the public one), the command line and the MCP server ([adr/0005](adr/0005-http-api-is-the-public-interface.md)).
Its section THE API holds the contract (finding the engine, errors, questions, streams; the developer's side is
[api.md](api.md)); the route reference comes with http-api ticket 07. It changes in the same commit as the behaviour it describes.

## Its structure

| Part | Holds |
|---|---|
| The opening (title, purpose) | What uiagent is for, before anything else |
| WHAT TO READ | One row per task: the commands and the sections to read. Each named section must be a heading |
| RULES FOR THE AGENT, HOW IT WORKS, WORKED EXAMPLEs | How to work, the words, two complete runs with real output |
| COMMANDS | The single commands and the command groups in prose, with the flows that tie them together |
| COMMAND REFERENCE | The lookup: per group a section with first a paragraph on what the group is for, then its exit codes, then a code block with each command's usage, what it does and an example. `call` holds every MCP tool with its arguments |
| COPILOT, The MCP tools | How an LLM client gets the tools, and a table of every tool by purpose; the arguments stay in `call` |
| Topic sections (CALL, BACKGROUND, SELECTORS, SCRIPTS, EXPLORATION, RUN LOGS, LIMITATIONS, ENVIRONMENT …) | One topic each |

A ticket that adds a command group adds its section to COMMAND REFERENCE in the same form, and a row to WHAT TO READ when it
opens a new task. Each fact has one place in the manual; other sections name that section instead of repeating it.

## The test

`tests/unit/test_manual.py` reads the parsers and the MCP server's tool list when it runs, so a new command, option or tool
fails it until the manual names it. It checks:

- every command and subcommand of `uiagent/__main__.py`, the groups in `uiagent/commands/`, `test`, `report`, `mcp-config`,
  `background` and `author` has a COMMAND REFERENCE entry whose usage names exactly its long options, a sentence on what it
  does and an example that the parsers accept (`_accepted`, `reference`, `problems`);
- each section of the reference opens with its purpose and has exit codes;
- every tool of `mcp_server.TOOLS` is named in "The MCP tools" and has a `call` entry naming each of its arguments
  (`mcp_problems`);
- the opening, WHAT TO READ and its headings, no pointer into the repo, the example Scripts are valid, and the lowest input
  policy is shown as `no-input`.

The exceptions are named in the test, each with its reason: `SHARED` (`--json`, `--url`, said once at the start of the
reference), `CALL` (`--args`, `--session`, `--background`, said once in `call`), `INTERNAL` (`session serve`, the session's own
process) and `HIDDEN` (options hidden from `--help`; today `studio --auto`, which only the engine uses). An option hidden from
`--help` that is not in `HIDDEN` fails (`hidden_problems`). Each check has a test that must fail on a made-up gap.

The test can't tell whether the prose is right. The black-box suite and the release tests run the exe as the manual says.
