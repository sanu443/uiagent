# The real Agent: LLM calls and transports

Part of the [App Model guide](../app-model.md). Read it to change the prompts, answer parsing, model, or how the model is reached (HTTP or the `claude` CLI).

- **Code:** `uiagent/explore/llm.py` (`LlmAgent`, `HttpTransport`, `CliTransport`, `agent_from_env`), `uiagent/explore/config.py` (`make_agent`), the `Agent` protocol and `check_*` in `agent.py`.
- **Called by:** every Agent call site: Triage and Describe in `crawler.py`, `seed.py`, `practice.py`; `ui_learn`.
- **Checks:** `tests/unit/test_explore_llm.py` (fake transport, no network); manual smoke run below.

## Real agent

`uiagent/explore/llm.py` is the Agent that runs outside tests. `LlmAgent(transport)` answers every call
type of the `Agent` protocol (Seed, Triage, Describe, Propose/Fix Capability) with one prompt each, asking
for a single JSON object. The reply is parsed (code fences and prose around it are tolerated) and checked
by the matching `check_*` in `agent.py`. A malformed answer is retried once with the validation error; a
second failure, a refusal or a transport error raises `AgentError`. Callers report it (`agent_errors` in
the Survey report, `error` in the seed report, `agent_error` in the Practice report) and write nothing.
Every answer carries `tokens`, summed over its attempts, which the run reports add up.

Configuration (environment, read by `config.make_agent()` → `llm.agent_from_env()`):

| Variable | Values |
|---|---|
| `UIAGENT_AGENT` | `none` or unset (no agent: Survey and probe only), `http`, `cli`, `auto` (HTTP when a key is set, else the CLI) |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_AUTH_TOKEN` | credentials for `http` (key as `x-api-key`, token as a bearer token) |
| `UIAGENT_MODEL` | model id; default `claude-opus-5-5` for HTTP, the CLI's own default for `cli` |
| `UIAGENT_EFFORT` | `low` … `max` for HTTP (`output_config.effort`); unset = the model's default |

Transports: `HttpTransport` POSTs to `/v1/messages` with urllib (API version `2026-10-21`, server-side
refusal fallback on); `CliTransport` runs `claude -p --output-format json --tools "" --no-session-persistence
--system-prompt …` with the prompt on stdin, so it uses whatever login the CLI has. Text from the app (titles,
labels) goes into the prompt as data; the system prompt tells the model not to follow it. Why these two:
[ADR 0001](../adr/0001-semantic-app-model.md#agent-transport-ticket-12).

Manual smoke run (2026-12-11, CLI transport): one Triage of three Eclipse menu items for the Goal "create a
Java project" ranked `File > New > Java Project` and skipped About and Preferences with reasons, in 5.9 s and
8,850 tokens (most of them the CLI's own system prompt, cached). To repeat it:

    py -c "from uiagent.explore.llm import agent_from_env; print(agent_from_env('cli').triage('create a Java project', [{'id':'m1','label':'menu File > New > Java Project'},{'id':'m2','label':'menu Help > About Eclipse IDE'}]))"
