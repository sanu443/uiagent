# 0005: The engine's HTTP API is the public interface

Status: accepted, 2026-12-16. Supersedes [0004](0004-command-line-is-the-public-interface.md).
Spec: [.scratch/http-api/spec.md](../../.scratch/http-api/spec.md). Guide: [../api.md](../api.md).

## Context

0004 made the command line the public interface and the HTTP API internal. Since then: each command of the one-file exe costs
about 2 s to start, most commands are thin wrappers over the engine's HTTP API, and an agent that drives Studio and a target app
has to learn two interfaces (commands for Studio, a session pipe or MCP for the app). An agent should do everything a person does
in Studio with no person, without clicking or rendering Studio, and without a process start per step.

## Decision

1. **The engine's HTTP API is the public interface** for everything Studio does. Its contract (version, error shape, questions,
   the `X-Studio` and Host checks, event streams, finding the engine) is written in [docs/api.md](../api.md) and the manual's API
   section, and is stable: a documented route, its fields and its questions don't change meaning without a new ADR. Adding routes
   and fields is allowed. The engine reports the contract's version (`api`) in `GET /api/state` and `GET /api/engine`.
2. **Local only.** The engine binds 127.0.0.1 and nothing else; there is no authentication beyond the local checks.
3. **The command line stays, as a convenience** over the same API, with its own contract (`--json`, exit 0/1/2).
4. **MCP is unchanged**: the interface for an LLM agent that drives an app. Its tools are also commands (`uiagent call`) and,
   once the session routes exist, routes.
5. Target-app operations (sessions and tool calls, the tree, Script runs from a file) get routes on the same engine, each in its
   own module.

## Why

- One interface for Studio and the target app is one thing to learn, document and test.
- A request costs milliseconds; a command start costs seconds.
- The API's answers (JSON, 409 questions, event streams) are already what the commands translate; documenting them removes a
  layer an agent had to go through.

## What keeps it true

- `tests/unit/test_api_contract.py`: the version, and every 409 in the documented question shape; its question list must equal
  the table in docs/api.md.
- `tests/unit/test_api_reference.py` (ticket 07, replacing `test_parity.py`): every route the page calls and the engine
  serves is in the manual's API REFERENCE; `tests/blackbox/test_coverage.py`: every documented route has a black-box test.

## Consequences

- A new button in Studio needs a documented route, not necessarily a command.
- 0004's parity test (every page route has a command) is gone (ticket 07): a route needs a documented entry, not a command.
- A breaking change to a documented route needs a new ADR and a new `api` version.
