# 08: An LLM plays the user through the API

**What to build:** The LLM group (replaces exe-blackbox-tests 10): the user-side LLM gets the manual and a goal and drives the API; start from branch exe-blackbox-tests-10 (5a0fde0).

Shared decisions: [spec](../spec.md).

**Blocked by:** 05, 07

**Status:** ready-for-human (merged into http-api; one real Notepad++ run needs the user's OK, boxes 2 and 5)

- [x] Fixed messages through the API: two conversations used in turn keep their own history, and one produces a Notepad++ Script
- [x] An LLM with only the build, the manual and a goal holds a conversation by id (at least two messages) through the API and publishes a Script, for Notepad++ and for Eclipse
- [x] It never writes the Script itself; the transcript is checked
- [x] The run log shows Studio's agent tried steps in the app over MCP before its draft
- [x] Each published Script then passes twice from a fresh start with no LLM and another Parameter value, judged by the witness and files
- [x] Opt-in only, two tries, a time limit, the report says which try passed; failed tries' transcripts kept; real LLM calls counted in the comments
- [x] Docs: `docs/blackbox-tests.md`, test map

## Comments

Built on `http-api-08` from the stopped `exe-blackbox-tests-10` work, ported to the API (`tests/blackbox/llm.py`,
`test_llm.py`, `fakes/fake_claude.py`, `fakes/fake_user.py`, `conftest.py`: `--llm`, `--llm-fake`, `--llm-model`,
fixtures `sides` and `tries`). Guide: docs/blackbox-tests.md "The LLM group".

Decisions (no user available):
- **The user's side drives the HTTP API from PowerShell**, as the manual's examples do: `claude -p` with only
  `PowerShell`, `Read`, `Glob`, no MCP, no exe. Its shell keeps no state between commands, so the Box holds `api.ps1`:
  the manual's own helper `api` (THE CONTRACT), cut out of the Box's AGENT_MANUAL.md at test time (a manual change
  that breaks it fails the group), with `$e` pointing at the Box's engine.json. It is told to dot-source it.
- **Judges, never an LLM**: the transcript (no other tool; no command that writes a file, starts or stops a program
  including uiagent.exe, or sends a step list / Python Script / zip of its own; at least two `POST .../chat`), the
  revisions (`source: agent` with a chat), the run log (an acting MCP call that worked before the first draft), the
  stored history, then two published runs with new values from a fresh app, judged by the Witness and files.
- **Fixed-message test** has no Approval part any more (bb-10 had one on the demo app): the ticket does not ask for it
  and A CONVERSATION BY ID's Approvals are covered without an LLM by the chats group. Chat B is a text-only question
  whose second answer must name what B was first asked ("France"): history kept per chat, also by the provider.
- **Real LLM calls are counted** as user-side starts plus the user messages stored in the try's chats (counted before
  the Box closes), shown per try in the summary section "LLM tries".

Found and fixed (unit test first):
- `POST /api/apps/APP/chats` with `project` and no `tools` gave the chat only the reading tools, so an API client's
  playground chat could not try one step (the CLI sends `for_script`). Now `project` counts as a Script chat like
  `script`/`for_script` (`test_studio_chats.py::test_a_new_script_chat_on_a_project_may_act_like_the_commands_one`);
  the manual's route entry documents `tools`, its default and `for_script`.
- Ported from bb-10: a background playground chat whose start command is the profile's `new_instance` starts it beside
  the user's open copy (`projects.starts_apart`; `test_mcp_background.py`). The user had Notepad++ open all along.
- Harness: `claude -p` refused `Read(./**)` for absolute paths (allowed `Read` now); a stream-json line whose
  `message` is text (a `permission_denied` event) crashed the transcript reader.

Seen (build of each commit, this PC, user's Notepad++ open, everything on hidden desktops with the Box's own
Notepad++ settings / new Eclipse workspace + configuration):
- `--llm-fake`: all four tests pass (fixed 1.5 min, Notepad++ 2 min, Eclipse 2.3 min); the must-fail test runs in every
  plain run of the group.
- Real, fixed messages: run 1 failed both tries (read-only tools: the bug above). Run 2: try 1 failed (the agent's
  draft checked "tab selected", the published run failed at that step), try 2 PASSED.
- Real, Eclipse: try 1 PASSED in 5 min (user side ~3 min, 2 turns; the draft passed its Test run, then both runs).
- Real, Notepad++ played: **not proven end to end.** Run 1: the user side held a 2-message chat through the API,
  Test-ran and published (its transcript passes `user_problems` offline), but the harness crashed reading the
  transcript (fixed since) and I stopped the run; a rerun was refused by the session's permission classifier (budget
  of two runs). Box 2 and box 5 stay open for Notepad++ played: run `pytest tests/blackbox/test_llm.py::
  test_an_llm_plays_the_user_for_notepad_pp --llm` once.
- **Real LLM calls: 28** = 3 user-side `claude -p` starts (Notepad++ played 2: its try 1, and its try 2, which started before the stop and sent one message; Eclipse 1) + 25 provider turns (fixed run 1: 8; run 2: 8; a fixed run started by mistake through `-k notepad_pp` and stopped: 4; Notepad++ played: 2 + 1; Eclipse: 2), counted from the summary lines, the kept chats and transcripts. A turn is one `claude -p` message (several model calls inside).
- Box 2 and box 5 are open for the Notepad++ half only (above). Kept transcripts of failed tries: `%TEMP%\uiagent-bb\1216-180307-20712`, `1216-180712-25524`, `1216-181558-6628` (the stopped Notepad++ run).

Follow-up (reading limited to the Box again):
- b32eaf7 had widened the user side's `Read(./**)` to any `Read`. The kept transcript shows why `./**` refused: the
  side read the Box by its 8.3 path (`C:\Users\ADMINI~1\...`). Now `read_rules` allows `Read(//c/.../Box/**)` in the
  short and the long form plus `Read(./**)`; plain `Glob` is no longer allowed (Read rules bound it).
- `user_problems(t, box)` fails a try whose transcript reads, globs or lists outside the Box (`outside_the_box`: `Read`,
  `Glob`, PowerShell `Get-Content`/`gc`/`cat`/`type`, `Get-ChildItem`/`ls`/`dir`, `Get-Item`, `Select-String`, `cd`
  and the like, `[IO.File]::`; `$env:` and `~` count as outside; other variables are not followed; a refused use read
  nothing). Must-fail cases in `test_the_transcript_judge_says_no_to_reading_outside_the_box` (16) and the fake
  `cheats` user now lists `..` first; allowed cases beside them. `--llm-fake`: all 29 tests of test_llm.py pass.
- The passing Eclipse run's folder (`1216-181838-23384`) is gone, so whether that try read outside the Box **cannot
  be checked**. The kept Notepad++ transcripts of the stopped run (`1216-181558-6628`) read only the Box (judged offline).
- Real, Notepad++ played (build of d1c28f6, run once by full node id with `--llm`): **try 1 PASSED** in 4.9 min, the
  transcript judged by the new `user_problems` (nothing read outside the Box), the chat held 2+ messages, the Script
  published by the chat's agent, then both runs from a fresh start passed (Witness and files). Boxes 2 and 5 ticked:
  Eclipse passed earlier, Notepad++ now.
- **Real LLM calls of this follow-up: 4** (1 user-side `claude -p` start + 3 provider turns, from the summary line).
  Ticket total: 28 + 4 = **32**.
