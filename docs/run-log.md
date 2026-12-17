# Test runs and the sanitized run log

How uiagent is tested on a PC whose data must stay there: [headless](headless.md), with a log that is safe to
read out. The code is `uiagent/headless.py` (the commands) and `uiagent/runlog.py` (the sanitizer, the log,
the failure report). Tests: `tests/unit/test_runlog.py`.

## The test loop this serves

uiagent is developed on one PC (home: Claude Code, the repo on GitHub) and tested against an app that only
exists on another (work: vFlash, driven by GitHub Copilot). Home publishes `uiagent.exe` and
[AGENT_MANUAL.md](../AGENT_MANUAL.md) as the GitHub release `test-latest`; the work PC downloads them (no
source, no build), runs `uiagent.exe test` or lets Copilot drive the app over MCP, and a person carries the
**failure report** back. How the release is built and published, and the prompts of both sides:
[release.md](release.md).

## Two ways to run, one log

| Way | Command | What drives the app |
|---|---|---|
| A Script (deterministic) | `uiagent.exe test <app>/<script> --start --names-only` | uiagent's Script runtime, no LLM |
| An agent over MCP | `uiagent.exe mcp-config --names-only --out uiagent-mcp.json`, then `copilot -p "<task>" --additional-mcp-config @uiagent-mcp.json --disable-builtin-mcps --allow-tool uiagent` | Copilot CLI calling uiagent's MCP tools (the accessibility tree) |

Both write the same kind of log (`UIAGENT_LOG`, default `%LOCALAPPDATA%\uiagent\logs\`, outside the repo so a
`git reset --hard` or a commit never touches it). `py -m uiagent report` turns the newest log into the report.

The log is **on by default**: `uiagent test` always writes one, and `uiagent mcp` (also the server every Studio
chat starts) writes one per server process when `UIAGENT_LOG` is unset. `UIAGENT_LOG=off` (or `0`, `no`, `none`,
`false`) switches the MCP server's log off; `uiagent test` still logs, to the default folder. The default log is
in standard mode; strict mode needs `--strict` or `UIAGENT_LOG_STRICT=1` (`mcp-config --strict` sets it), and
names-only mode (the work loop's) `--names-only` or `UIAGENT_LOG_NAMES_ONLY=1`. `run.start` and `mcp.init`
record the mode, and `report` reads it back so its self-check matches.

### `uiagent test`

`<target>`: a `script.json`, a Script folder, a Python Script (`.py`), or `<app>/<script>` under the workspace
(`--workspace`, `UIAGENT_WORKSPACE`, else the repo's `workspace/`; the exe carries `workspace/apps`). Options:
`--param k=v`, `--params-file F` (a JSON object of Parameter values kept on the PC, below `--param`),
`--names-only`, `--start` (start the
app from its `app.json` `exe` when it isn't running, `studio/runs.py` `start_or_attach`), `--strict`,
`--redact FILE`, `--log PATH`, `--goal TEXT` (or `UIAGENT_TEST_GOAL`), `--timeout S` (per step, default 10),
`--background` (the whole run on a hidden desktop, with `--use-open` / `--new-instance` when the app is already
open: [background.md](background.md)), `--json`. It prints `::step ok|fail` lines (sanitized), the log's path on stderr, and on failure the report.
Exit code: 0 passed, 1 a step failed, 2 the Script or the app was not found, or a `::question` to answer with a flag.

**Through the engine**: `POST /api/runs {command: "test", target, ...}` (`studio/runfiles.py`) runs the same command as a
child of the engine, a long operation ([api.md](api.md#long-operations)): its lines and `::step` lines become events, and
its result has the log's path (`log`, from the stderr line) and, on failure, the report (`report`, `runlog.report`). `log`
in the body is `--log`; the default is the engine's `UIAGENT_LOG` or `%LOCALAPPDATA%\uiagent\logs`, as here.

A step-list Script runs through `script.run(..., diagnose=True)`: a failed step also carries `screen`, the app's
interactive controls at that moment (`runlog.screen_of`). A Python Script runs as a child process with
`UIAGENT_LOG` set, so each `script.step()` writes a `py.step` event.

### `uiagent mcp-config`

Prints the `mcpServers` entry for Copilot CLI and Claude Code (`type: stdio`, this Python or exe, `UIAGENT_LOG`, and
`UIAGENT_LOG_STRICT` / `UIAGENT_REDACT_FILE` when asked; `--background`: [background.md](background.md)). The MCP server (`mcp_server.Server`) logs `mcp.init`
and one `mcp.call` per tool call: tool, arguments, ok, seconds, and the result or error. A failed call on the app
(any tool but `ui_windows`, `ui_attach`, `ui_start`, `ui_policy`, the recipe recorder, `ui_note_*` and `ui_log`) also carries
`screen`: the app's interactive controls right after the failure.

**What the agent was trying.** A tool call log shows what the agent did, not why, and an agent that gives up
may not have a failed call at all. So the MCP `INSTRUCTIONS` ask the agent to write its own run notes with the
`ui_log` tool, which never touches the app: `plan` (once, its approach), `step` (before each attempt), `finding`
(what it learned about the app), and `result` (once at the end: `ok` and why; a failed result carries `screen`
too). They are logged as `agent.<kind>` events, sanitized like everything else. In Studio `ui_log` is a read
tool (`studio/providers.py` `READ_TOOLS`).

### `uiagent report [log or folder] [--goal] [--commit]`

The report has the test loop's template fields (commit, goal, failed stage, expected, actual, error type,
sanitized error message, likely cause, screen), filled from the log where it can, and `<…>` where a person or
agent must write (likely cause). Then, when the log has them: what changed during the failed step, the agent's
own notes (last 15), the last 15 MCP calls, and up to 60 lines of the controls on screen.

Which failure it reports, first match wins: a failed Script step; a load or launch error; the agent's
`result` with `ok=false` (its verdict, the last failed call, the screen it logged); a failed MCP call when the
agent wrote no verdict. An agent's `ok=true` verdict is a pass even when some calls failed on the way. A **self-check** on stderr lists lines that still look
private (a path separator, `@`, a dotted or long number, a name this PC or the redact file knows).

## What the sanitizer hides

Every string of every event, and every line these commands print (`runlog.Sanitizer`, its docstring is the
exact order). **Names-only mode** runs only the first two rows (secrets, redact-file terms) and keeps the rest;
its self-check looks only for those. The redact file defaults to `%LOCALAPPDATA%\uiagent\local\redact.txt`
(`runlog.default_redact_file`) when none is given.

| Found | Becomes |
|---|---|
| Secrets, in every mode: GitHub/API tokens, `Bearer …`, the value after `password=`, `token:`, `api_key=` … | `<SECRET>` |
| Terms from the redact file (`--redact` / `UIAGENT_REDACT_FILE`; one per line, `term => <VEHICLE>` picks the placeholder) | `<PROJECT>` or the chosen one |
| URLs, e-mail addresses | `<URL>`, `<USER>` |
| Drive, UNC, `%VAR%\`, `~\` and Unix paths, any token with a backslash; quoted paths whole | `<PATH>` |
| File names with a data extension (`.vflashpack`, `.hex`, `.s19`, `.odx`, `.pdx`, `.cdd`, `.dbc`, `.arxml`, `.a2l`, `.xml`, `.lic`, …) | `<FILE>` |
| This PC's user, computer and domain names | `<USER>`, `<HOST>` |
| IPv4/IPv6, GUIDs, MACs, version strings (`1.2.3`), digit runs of 5+, serial-like tokens (letters + 3+ digits) | `<IP>`, `<ID>` |
| Strict mode only: quoted text and title/name/value fields that are not a generic label (`GENERIC_UI`, extra ones from `UIAGENT_LOG_ALLOW`) and not the name of a command control (button, menu item, tab, checkbox, … `COMMAND_ROLES`) or a field's `label=` | `<UI TEXT>` |

Strict mode is meant for the work PC: window titles, documents, fields, list/tree/grid items and plain text (where
a project's data shows) go, while the app's own button and menu words stay, so a selector can still be fixed
from the report. Strings longer than 4000 characters are cut. Screenshots are never logged (`ui_screenshot`
logs `<image>`).

**Limits.** Patterns can't know every private word: a project name with no digits in a button label or a step's
text (a Script's own words, or a Parameter value filled into it) passes unless the redact file names it. The
report is meant to be read by a person before it leaves the PC; the self-check only points at likely leaks. A
git commit hash and message in the report are uiagent's own (`RAW_FIELDS`).

## Log format

One JSON object per line: `{"t": "12:03:04.512", "s": 1.234, "src": "test"|"mcp"|"py", "kind": …, …}`. Kinds:
`run.start` (target, goal, commit, strict, names_only), `run.started_app`, `script.start` (`script_title`, total, steps),
`script.step` (index, text, ok, seconds; `no_reaction` when the action showed no change within 2 s; `method`: how a `click` was done, `invoke`, `message:click`; a failure adds expected, found, change, screen), `script.done`,
`py.step`, `run.done`, `run.error` (stage: load / launch / run / question, the last with `flags`), `run.open` (an app left running in the
background), `mcp.init`, `mcp.call` (a failed one on the app
adds `screen`), `agent.plan` / `agent.step` / `agent.finding` (`text`), `agent.result` (`text`, `ok`, and
`screen` when not ok).

## Tests

`tests/unit/test_runlog.py`: the sanitizer, the failure report and self-check, `uiagent test` on the fake Script
app (pass, fail, missing), the MCP call log, the agent's notes and verdict in the report (failed and passed), the
server logging by default and `UIAGENT_LOG=off`, `mcp-config`, names-only mode, secrets, the default redact file,
`--params-file`, `--version`.
