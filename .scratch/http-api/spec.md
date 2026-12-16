# The engine's HTTP API is uiagent's public interface

**Status:** ready-for-agent

Comes from the user's direction of 2026-12-16 (`uiagent-api-handoff.md`). Builds on, and re-plans the rest of,
[exe-blackbox-tests](../exe-blackbox-tests/spec.md): its tickets 01–08 and 12–18 stay; 09, 10 and 11 are replaced here (see
"What happens to the earlier spec"). Tickets: [issues/](issues/), dependency table at the end.
Baseline: the branch `exe-blackbox-tests` at `fede658`; integration branch `http-api`.

## Problem Statement

An agent should be able to do everything a person does in the Studio window programmatically: with no person, without
clicking or rendering Studio, and without paying a process start per step. Today the documented interface is the command
line (ADR 0004). Each command of the one-file exe costs about 2 s to start, and most commands are only thin wrappers over the
engine's HTTP API, which is called "internal". Operations on the target app itself (tree, sessions, tool calls, Script runs from
a file) don't go through the engine at all, so an agent has to learn two interfaces.

## Solution

- **The engine's HTTP API is the public interface** for everything Studio does, with a documented, stable contract. It stays
  bound to 127.0.0.1. A new ADR supersedes ADR 0004.
- **Target-app operations get routes on the same engine**: sessions and tool calls, the tree (one read and a watch stream),
  and running Scripts. Each session stays in its own process so a hung UIA call can be killed; the engine relays.
- **No new Python layer.** Python callers use HTTP. `uiagent/studio/client.py` may be documented as a usable helper, and
  `uiagent.session.Session` stays importable for in-process driving.
- **The CLI stays, as a convenience.** Its start time is fixed cheaply (a measured choice between `--onedir` and running from
  source).
- **`AGENT_MANUAL.md` becomes the API's manual**, the CLI a secondary section. The completeness guarantee moves from
  "every page route has a command" to "every route is documented in the manual, and every documented route has a black-box test".
- **The black-box suite drives the API** of an engine started from the build, and keeps a small CLI group.

## User Stories

1. As an agent, I want one interface for Studio and for the target app, so that I learn and document one thing.
2. As an agent, I want each step to cost milliseconds plus the app's own time, so that many small steps are affordable.
3. As an agent, I want to find or start the engine of a data folder in one documented way, so that I never guess a port.
4. As an agent, I want every refusal to be a documented question with the field that answers it, so that I never wait for a person.
5. As an agent, I want long operations (chat turns, runs, jobs, tree watch) as documented event streams, with a way to pick them up
   again by id.
6. As an agent, I want to open sessions on two apps and call MCP tools on each through the engine, so that I need no MCP client.
7. As a user, I want a hung UIA call in one session never to hang the engine or the other sessions.
8. As a tester, I want the whole accessibility tree and its changes from the engine, so that a witness needs no extra process start.
9. As a tester, I want to run a Script file (step list or Python) through the engine, in the background, with its run log.
10. As a Python caller, I want to use plain HTTP or the documented client helper, and `Session` for in-process driving.
11. As a CLI user, I want a command to start in well under a second, so that the CLI stays pleasant.
12. As an agent on the work PC, I want the manual to describe the API first and the CLI second, so that I read only what I need.
13. As a developer, I want a test that fails when a route the page uses is not documented, so that the contract can't drift.
14. As a developer, I want a test that fails when a documented route has no black-box test, with few, explained exceptions.
15. As a developer, I want the black-box suite to start the engine once per Box and talk HTTP, so that it runs much faster.
16. As a developer, I want an LLM that plays the user to drive the API, so that the end-to-end test matches how agents work.
17. As a user, I want a release to require a passed suite on the exact build it publishes, and the work PC's release tests to
    use the same interface.

## Implementation Decisions

**Contract (ticket 01 writes it down; later tickets follow it)**
- The guide for developers is `docs/api.md` (contract rules, how routes are organised, adding one). The reference for users
  is the API section of `AGENT_MANUAL.md`.
- Stable means: a documented route, its fields and its questions don't change meaning without a new ADR; adding fields or routes
  is allowed. The engine reports an API version in `GET /api/state` (and `GET /api/engine`).
- Errors: one documented JSON shape for 4xx/5xx. **Questions** are 409s with a documented key naming what is asked and the
  request field that answers it (`danger` → `confirm`, `project_open` → `switch`, `already_open` → `new_instance`/`use_open`,
  `needs_app`, `needs_project`, `real_project`/`no_playground` → `confirm_real`, explore-first, `needs_app_model`). Keep the
  existing shapes; document them, and normalise only where two routes disagree.
- Requests that change anything carry `X-Studio: 1` and a local Host; this stays and is documented.
- Finding the engine: `engine.json` in the data folder, or start one with `uiagent studio --auto` (or any CLI command). Both
  documented. Local only: never bound to anything but 127.0.0.1.
- Event streams: `text/event-stream`, the existing event names, documented per route, each resumable by an id where the engine
  already supports it (chat events, job events).

**Target-app routes**
- New routes live in their own modules, plugged into server.py's dispatch the way `engine.route` is, to keep server.py and
  merges small.
- A session is a process of its own (`uiagent/sessions.py`); the engine starts, lists, relays to and kills them. A tool call that
  doesn't answer within its time limit is reported and the session can be killed; the engine and other sessions keep working.
- The tree (one read, and a watch as an event stream) and the other reads (`windows`, `snapshot`, `find`, `describe`, `menu`)
  go through the warm session processes, never a new process per read (see the amendment below).
- Script runs from a file (`run-script`, `run-py`, `test`) get routes with the same event-stream shape as the existing Script
  run route, including Background runs and the run log.
- The session pipe stays for the CLI's `call`/`session`, which may keep using it directly.

**CLI and build**
- Measure (cold and warm, 10 starts each) one-file exe, `--onedir`, and `py -m uiagent` from source. Choose the release shape by the
  numbers. The release stays a frozen build the work PC runs without installing anything (Python on the work PC is not
  required); running from source is documented as an alternative.
- The two-exe split (headless `uiagent.exe`, windowed `uiagent-studio.exe`) stays unless the measurement ticket shows a reason.

**Manual and guarantees**
- `AGENT_MANUAL.md`: purpose → finding/starting the engine → the contract (errors, questions, streams) → API reference grouped
  by task → MCP tools → CLI (secondary, as today's command reference, shorter where a route covers it).
- `tests/unit/test_parity.py` is replaced by a test that every route the page calls, and every route the engine serves, is in
  the manual's API reference (page routes come from `tests/unit/routes.py`; served routes from the server's dispatch or its
  docstring, the ticket decides). `tests/unit/test_manual.py` keeps checking commands and MCP tools.
- ADR 0005 supersedes 0004; ADR 0004 gets `Status: superseded by 0005`. GLOSSARY: API, engine, headless (headless now means
  "through the API, the CLI or MCP, not by clicking in Studio").

**Black-box suite**
- Still never imports uiagent (its HTTP client is stdlib in `tests/blackbox/`). The Box starts the build's engine once
  (`studio --auto`, its own data folder and port, on its hidden desktop) and gives tests an `api` beside `run`.
- Groups test Studio's functions through routes; a small CLI group checks the CLI's contract (`--json`, exit codes 0/1/2) on a few
  commands. The witness may use the tree watch route.

## Testing Decisions

- New routes are built test-first on the existing fakes (`tests/unit/fakeprovider.py`, `tests/unit/scriptapp.py`, the demo app),
  then covered by the black-box suite on the build.
- A good test checks what the manual promises (status, JSON fields, event order, what the app showed), never internals.
- The witness and files decide a Script run, never the Script's own "passed" or an LLM.
- The LLM group stays opt-in, three tests at most, two tries each; at home both sides are Claude. Keep count of real calls.
- Each group keeps a test that must fail.

## What happens to the earlier spec

- exe-blackbox-tests **09** (rest of Studio, CLI groups, "every manual command has a black-box test"): replaced by tickets 05 and 06
  here. Its branch `exe-blackbox-tests-09` (`3d13398`) is source material: reuse its fixtures and scenarios, ported to routes.
- **10** (LLM plays the user): replaced by ticket 07. Branch `exe-blackbox-tests-10` (`5a0fde0`, the stopped WIP preserved) is source
  material: `fake_claude.py`, transcript checks and `llm.py` stay useful.
- **11** (release needs the suite): replaced by ticket 09 here.
- 02, 04, 12, 13, 17 are reworked by tickets 01, 03, 04, 05, 08 here; their code stays where it still holds.

## Out of Scope

- Control from other PCs; authentication beyond the local checks.
- A new Python client layer; MCP for driving uiagent itself; the window technology (PWA vs Electron).
- Publishing a release, merging into `main`, pushing, removing worktrees: these wait for the user.

## Amendment: architecture review (2026-12-16, agreed with the user)

Where the time goes: a command start 0.4–2 s (gone with the API); an HTTP request to the engine a few ms; UIA reads
about 1 ms per element (Eclipse 0.4–0.7 s per read), and every action reads the whole app at least twice. So after the API,
the cost of a step is the reads, not the interface.

- **Keep:** one engine owning all state; HTTP + event streams on 127.0.0.1, stdlib; one process per session, relayed by the engine.
  Not worth it: WebSockets, gRPC, a binary protocol, sessions as threads inside the engine.
- **Reads go through warm sessions**, never a new process per read (that would bring back the start cost). Separate processes are
  needed for two reasons: a process sees only its own desktop's apps, and only a process can be killed when UIA hangs.
- **UIA's own `ConnectionTimeout`/`TransactionTimeout`** are set, so most hangs end in bounded time inside the process; killing the
  session stays the fallback.
- **One shape for every long operation** (runs, jobs, turns, the tree watch): an id at once, resumable events, cancel, a final
  state. Today a Script run stops when its HTTP reader goes away; with this shape it doesn't (ticket 06).
- **Read less per step** (ticket 10): scoped reads, an optional change report, waits on a scope, UIA events tried behind a switch.

## Dependencies

| Ticket | Blocked by |
|---|---|
| 01 Contract and ADR 0005 | none |
| 02 Sessions and tool calls through the engine | 01 |
| 03 Reads and the tree through sessions, UIA timeouts | 01, 02 |
| 04 CLI start time and build shape | none |
| 05 The black-box suite drives the API (and ports 09's groups) | 01 |
| 06 Long operations, and Script runs from a file | 01 |
| 07 The manual is the API's manual; coverage tests | 02, 03, 05, 06 |
| 08 An LLM plays the user through the API | 05, 07 |
| 09 Release: build, release tests on the API, the suite gates publishing | 04, 07, 08 |
| 10 Read less per step | none |
