"""Ticket 12: the real Agent (LlmAgent) over a fake transport. No network, no CLI."""
import json

import pytest

from uiagent.explore.agent import AgentError
from uiagent.explore.llm import CliTransport, HttpTransport, LlmAgent, agent_from_env


class FakeTransport:
    """Replies with the queued texts in order; records every (system, prompt)."""

    def __init__(self, *replies, tokens=7):
        self.replies, self.tokens, self.prompts = list(replies), tokens, []

    def complete(self, system, prompt):
        self.prompts.append((system, prompt))
        return self.replies.pop(0), self.tokens


CARD = {"cards": [{"state": "cls:a", "purpose": "Create a project", "area": "Projects",
                   "fields": [{"name": "Project name", "meaning": "its name"}], "constraints": [], "danger": []}],
        "areas": [{"name": "Projects", "summary": "projects"}]}


def test_describe_parses_a_fenced_json_answer_and_reports_tokens():
    t = FakeTransport("Here you go:\n```json\n" + json.dumps(CARD) + "\n```")
    ans = LlmAgent(t).describe({"app": "x", "states": {"cls:a": {"title": "New", "controls": []}}, "steps": []})
    assert ans["cards"][0]["purpose"] == "Create a project"
    assert ans["tokens"] == 7
    assert "cls:a" in t.prompts[0][1]          # the Episode reaches the model


def test_a_malformed_answer_is_retried_once_with_the_error_then_accepted():
    t = FakeTransport("not json at all", json.dumps({"rank": ["m1"], "skip": [{"id": "m2", "reason": "help"}]}))
    ans = LlmAgent(t).triage("create project", [{"id": "m1", "label": "File > New"}, {"id": "m2", "label": "Help"}])
    assert ans["skip"][0]["id"] == "m2"
    assert ans["tokens"] == 14                 # both calls counted
    assert "rejected" in t.prompts[1][1]


def test_an_answer_still_malformed_after_retry_raises_agent_error():
    t = FakeTransport(json.dumps({"rank": ["zzz"]}), json.dumps({"rank": ["zzz"]}))
    with pytest.raises(AgentError, match="unknown item ids"):
        LlmAgent(t).triage("g", [{"id": "m1", "label": "File"}])


def test_a_transport_failure_is_an_agent_error_not_a_crash():
    class Down:
        def complete(self, system, prompt):
            raise OSError("connection refused")
    with pytest.raises(AgentError, match="connection refused"):
        LlmAgent(Down()).seed("app", "docs")


def test_capability_calls_validate_the_capability_shape():
    cap = {"name": "create-java-project", "params": {}, "preconditions": [],
           "steps": [{"do": "menu", "value": "File > New > Java Project"}],
           "postcondition": [{"target": "treeitem \"Demo\"", "state": "exists"}]}
    t = FakeTransport(json.dumps({"name": "x"}), json.dumps(cap), json.dumps(cap))
    agent = LlmAgent(t)
    assert agent.propose_capability("create project", {"screens": []})["name"] == "create-java-project"
    assert agent.fix_capability(cap, {"step": 0, "error": "no menu"})["steps"][0]["do"] == "menu"


def test_http_transport_builds_a_messages_request_and_sums_usage():
    sent = {}

    def opener(req, timeout):
        sent["url"], sent["headers"] = req.full_url, dict(req.header_items())
        sent["body"] = json.loads(req.data)
        body = {"stop_reason": "end_turn",
                "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{\"ok\": 1}"}],
                "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 5}}

        class R:
            def read(self):
                return json.dumps(body).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R()

    text, tokens = HttpTransport(key="k", model="claude-opus-5-5", opener=opener).complete("sys", "hi")
    assert text == "{\"ok\": 1}" and tokens == 125
    assert sent["url"].endswith("/v1/messages")
    assert sent["headers"]["X-api-key"] == "k"
    assert sent["body"]["model"] == "claude-opus-5-5"
    assert sent["body"]["system"] == "sys"
    assert sent["body"]["messages"] == [{"role": "user", "content": "hi"}]


def test_http_transport_treats_a_refusal_as_an_error():
    def opener(req, timeout):
        class R:
            def read(self):
                return json.dumps({"stop_reason": "refusal", "content": [], "usage": {}}).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return R()
    with pytest.raises(RuntimeError, match="refusal"):
        HttpTransport(key="k", opener=opener).complete("s", "p")


def test_cli_transport_reads_the_result_and_usage_of_claude_json_output():
    seen = {}

    def run(argv, stdin):
        seen["argv"], seen["stdin"] = argv, stdin
        return json.dumps({"type": "result", "is_error": False, "result": "{\"a\": 1}",
                           "usage": {"input_tokens": 3, "output_tokens": 4, "cache_creation_input_tokens": 10}})

    text, tokens = CliTransport(exe="claude", run=run).complete("sys", "the prompt")
    assert text == "{\"a\": 1}" and tokens == 17
    assert seen["stdin"] == "the prompt"
    assert {"-p", "--output-format", "json", "--tools", "", "--system-prompt", "sys"} <= set(seen["argv"])


def test_cli_transport_reports_an_error_result():
    run = lambda argv, stdin: json.dumps({"type": "result", "is_error": True, "result": "Not logged in"})
    with pytest.raises(RuntimeError, match="Not logged in"):
        CliTransport(exe="claude", run=run).complete("s", "p")


def test_agent_from_env_picks_the_transport(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert isinstance(agent_from_env("http").transport, HttpTransport)
    assert isinstance(agent_from_env("auto").transport, HttpTransport)
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    assert isinstance(agent_from_env("cli").transport, CliTransport)
    with pytest.raises(AgentError):
        agent_from_env("http")
    with pytest.raises(AgentError, match="UIAGENT_AGENT"):
        agent_from_env("gpt")


def test_a_capability_whose_postcondition_only_sees_a_dialog_close_is_rejected():
    from uiagent.explore.agent import check_capability
    cap = {"name": "c", "steps": [{"do": "menu", "value": "File > New"}],
           "postcondition": [{"target": "window \"New\"", "state": "gone"}]}
    with pytest.raises(AgentError, match="exists"):
        check_capability(cap)
