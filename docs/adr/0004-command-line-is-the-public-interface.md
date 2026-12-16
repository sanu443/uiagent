# 0004: The command line is the public interface; Studio's HTTP API is internal

Status: superseded by [0005](0005-http-api-is-the-public-interface.md) (accepted 2026-12-16). Spec: [.scratch/exe-blackbox-tests/spec.md](../../.scratch/exe-blackbox-tests/spec.md).
Guide: [../headless.md](../headless.md).

## Context

Everything Studio does has to work without its page: for agents, for tests and on PCs that get only `uiagent.exe` and its manual.
Studio's page already talks to a local HTTP API, and the commands use the same one, so either could have been documented as
the interface others build on.

## Decision

1. **The commands are the public interface.** The manual documents them, the black-box tests use them, and they keep their
   contract: `--json` gives one object; exit 0 done, 1 failed, 2 a question that names the flag answering it.
2. **The HTTP API is internal.** It may change with the page in any commit, and neither the manual nor a test of the exe uses it.
3. **MCP is the second public interface**, for agents that drive an app. Its tools are also commands (`uiagent call`).

## Why

- A command needs no port, no server started by hand and no HTTP client. Any agent with a shell can use it; the engine starts
  when a command needs it.
- The API speaks in the page's terms (event streams, 409 answers that the page turns into dialogs). The commands turn the same
  answers into text, one JSON object and an exit code.
- One documented interface is one thing to keep stable and to test.

## What keeps it true

- `tests/unit/test_parity.py` reads the routes that the page calls (`routes.py`) and fails when one has no command. Exempt are
  only the two that open a window for the user (a file picker, an Explorer window).
- `tests/unit/test_manual.py` fails when a command or option is missing from the manual.

## Consequences

- A new button in Studio needs a command in the same change.
- A program that wants to use uiagent starts a process per command. The one-file exe takes seconds to start, so what needs many
  quick steps uses MCP, which is one process for all of them.
