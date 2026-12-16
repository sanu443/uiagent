# Ticket 10 run report: a new agent with only the exe and the manual

Date: 2026-12-16. Windows 11, Notepad++ 8.9.8.1, Eclipse 4.42.0. Agents: new `claude -p` (sonnet), started by `acceptance-test.ps1` with
`docs/prompts/acceptance-test.md`, in a new folder with `uiagent.exe` and `AGENT_MANUAL.md`, no Python or repo on PATH, a new data folder,
and an allow list of the exe, its MCP server and files in that folder. The user's session was locked, so nothing here says anything
about focus or the cursor.

| Round | Build | Result | What came of it |
|---|---|---|---|
| 1 ([report](10/round1.md)) | 0ea8b63 | FAILED: Notepad++ complete; Eclipse not found by `app find` | a857ac9: search on disk, missing files named, `selected`/`expanded`/`collapsed` in Scripts, manual |
| 2 ([report](10/round2.md)) | a857ac9 | **PASSED**, 69 turns, 13.5 min, no refused call | 6e06fe0, 2a26454: the text area in the snapshot, a moment without windows, manual |
| 3 ([report](10/round3.md)) | 2a26454 | **PASSED**, 82 turns, 15.8 min, one refused call (below) | c893113, f05d885: Script checks, `context_menu`, manual |
| 4 | f05d885 | **NOT COMPLETED**: the Claude account's usage limit stopped it after the five Notepad++ tasks, before Eclipse was started | none |
| 5 ([report](10/round5.md)) | 84176fd | **PASSED**, both apps, about 14 min | 2c9f681: window patterns escaped, the manual rewritten to need nothing else |
| 6 ([report](10/round6.md)) | 2c9f681 | **PASSED**, both apps, also a Script written by hand for each | 19ad70d: checks judged alike everywhere, batch steps refused, quoting rules, messages |

Four agents finished unaided (rounds 2, 3, 5 and 6). The fixes after round 6 were checked with commands only. After round 4
**no agent had done the Eclipse half** on that build. What was run there instead, without an
LLM, is under "Without the CLIs". To complete it: `.\acceptance-test.ps1 -Folder <new folder>`.

- Transcripts of rounds 2 and 3: every command was `.\uiagent.exe ...`, every file tool stayed in the agent's folder. They never read
  the source. Round 3's refused call was its own: `${text}` in double quotes in PowerShell. It reworded the message and went on.
- Round 2's Scripts were checked by the Scripts themselves, the agent's `ui_verify` and the project folders on disk. There was no
  separate witness as in ticket 09.

## The fault round 3 found

A Script's check ignored the keys it didn't know: `count: 99` with one tab open passed, and so did a false `name`. `wait` ignored
every state except `gone`. A chat's Script had been published with such checks. Now all keys of `ui_verify` are evaluated in `expect`, `wait`, an
action's `expect` and `postcondition`; unknown ones are refused on saving, and fail the run in Scripts saved earlier.
**Scripts made before this, also ticket 09's, may have passed without checking what they say.** Rerun them on this build.

## Without the CLIs (neither Claude nor Copilot on PATH; by commands, no LLM)

On f05d885: engine, `app add`, `project import`, `script save`; `test-run`, `publish` and `operator run` of a Script on Eclipse
([the Script](10/eclipse-script-no-llm.json), from round 3; projects on disk) and `test-run` on Notepad++; `call` on Eclipse; a Script with a false `count` fails;
an unknown key is refused; `params`, `operator export`, `model export`, `python save`.
On 6e06fe0: `operator run`, `call`, MCP and a Survey on Notepad++. MCP on Eclipse was not tried without the CLIs: my two calls had wrong
arguments, and it worked in rounds 2 and 3.
On 0ea8b63: `provider status` says "not installed"; `provider login`, `chat say`, `author say` exit 1 and say which program is missing; an
Exploration falls back to a Survey and says so.

## Left on the machine

- `%APPDATA%\Notepad++`: unchanged. Eclipse `configuration`: 8 new `.log` files and 3 unpacked icons. `~\.eclipse\...\setups`: entries for
  three test workspaces (round2, round3, nocli). Not edited by hand.
- Round 4's engine and MCP server were still running after the limit; they were stopped.
