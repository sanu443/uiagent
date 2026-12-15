# Ticket 07 run report: Excel, an agent writes, tests and hands over the table-and-sort Script

Date: 2026-12-15. Microsoft 365 Excel, native UIA client (`UIAGENT_BACKEND` unset: Bitdefender blocks the .NET
bridge on this PC, see ASSUMPTIONS A9). Studio: its own instance (port 8772, `UIAGENT_STUDIO_DIR` under
`%LOCALAPPDATA%\uiagent\`), `UIAGENT_MAX_POLICY=headless`. Author: Claude Code through `py -m uiagent author …`
only, saying what a person would say. Status: **the Script is done and Published; the opt-in integration test is
written but was not run to the end** (the user stopped the Excel tests at about 14:40).

## Provider

The ticket asks for Copilot. Two Copilot attempts failed (below); on 2026-12-15 the user decided that on this home
PC Studio chats use the **Claude** provider (Copilot remains the corporate target). The delivered Script was written
by Claude (`sonnet`).

Copilot facts, from its own logs (`~\.copilot\logs`, `~\.copilot\session-state\*\events.jsonl`): CLI 1.0.127,
signed in to a personal github.com account, no managed policy, model **gpt-5.6-luna** (the account default: Studio
sets none), uiagent's MCP tools ran and shell/write were denied as Studio asks. So Copilot was configured correctly;
the failures were uiagent bugs and the model's choices.

## Results

| | Copilot, attempt 1 (13:25) | Copilot, attempt 2 (13:57) | Claude (14:17) |
|---|---|---|---|
| Author turns | 2 | 1 (killed mid-turn) | 2: the task; relay of the failed Test run (`say ""`) |
| Agent time | ~1 + ~1 min | ~6 min, 29 model calls, 46 tool calls | ~9 min, then ~3 min |
| Approvals | 1 (Enter on the Start screen), spent by a failed action | 0 | 0 (the playground counted as a Sandbox) |
| Outcome | untested draft from the docs | no draft (turn killed) | revision 1 failed at step 1 (a selector uiagent couldn't parse; fixed, 7e7fac0), revision 2 passed twice |
| Test runs | 0 | 0 | 3: 1 failed (0.2 s), then 70.9 s and 71.1 s passed |
| Published | – | – | revision 2 (14:37) |

Copilot attempt 1 failed because the agent used `double_click` (always a physical click, refused under headless)
on the Start screen's "Blank workbook", then asked to press Enter; the approval was spent by an attempt that failed
("no application attached"), and the retries became new requests. Attempt 2's failures: "no window of this
application has a native menu bar", keyboard policy refused by the cap, "element does not support RangeValue", a
UIA COMError, `edit "Name Box"` not found, two `window "Create Table"` matched.

## Oracle (independent, read-only UIA tree + the file on disk)

- After Test run 2 (Salary descending): header Name/Department/Salary; rows Dan 7300, Bogdan 6100, Elena 5000,
  Florin 4600, Ana 4200, Carmen 3900; file saved. `claude-oracle2.txt`: "everything there".
- After Test run 3 (Department ascending, other parameter values): rows HR, HR, IT, IT, Sales, Sales; file saved.
  `claude-oracle3.txt`: "everything there".
- Negative check (run 3's workbook checked against "Salary descending" and a missing file): the oracle reported
  both "rows are not sorted by Salary descending" and "no saved file". `oracle-negative.txt`.

No COM or scripting API anywhere: the Script and the oracle use only UIA patterns and posted window messages.

## uiagent fixes made for this ticket (all general, test first, unit suite green: 337 passed)

| Commit | Fix |
|---|---|
| a4fc3f5 | `UIAGENT_MAX_POLICY`: a PC-wide cap on input policies, passed to Studio chats |
| 14550df | An approval is spent only by an action that ran; a chat's MCP server re-attaches to its pinned app |
| a5939a4 | Model guidance: prefer `click`; `double_click`/`right_click` are physical; `context_menu` for right-click menus |
| ea57f9a | Sandbox for apps whose titles never name the Project: Studio remembers the instance it started on it |
| 3060cc7 | An action refused by the input policy or a malformed selector keeps its approval |
| 6f0175d | A chat turn is saved while it runs (a killed turn no longer leaves an empty record); the Author client shows a tool's input from its first event |
| 46657df | `ui_act` waits out a tree UIA can't read right after an action that ran |
| 7e7fac0 | Selectors: a pseudo right after an AutomationId (`#FileTabButton:nth(0)`) parses |

## Left to do

- Run `tests/integration/test_excel_authored.py` (`UIAGENT_EXCEL_AUTHORED=1`) once to completion and record it.
- Copilot's "dropped 8192 events … for an unregistered session" (a long turn's stream partly lost in Studio):
  not investigated.

## Evidence

`excel-07/`: author client output per turn and Test run (`copilot-*`, `claude-t1/t2`, `claude-run1..3`), the
Script and Publish output, the oracle outputs, Studio's run records (`run-records/`), and the failed Copilot chats
with their approval file (`copilot-studio/`). The Published Script and its chat: `workspace/apps/excel/scripts/
employee-table-create-sort-and-save/`.
