"""The injected Agent: the only place Exploration asks an LLM anything.

Call types (inputs and answers are plain dicts; an answer may carry `tokens`, the tokens it used):

| Method | Input | Answer |
|---|---|---|
| `seed(app, docs)` | docs text | `{"purpose", "areas": [{"name", "open_when"}], "terms": [{"term", "meaning"}], "goals": [str]}` |
| `triage(goal, items)` | Goal + `[{"id", "label"}]` | `{"rank": [id], "skip": [{"id", "reason"}]}` |
| `describe(episode)` | `{"app", "areas": [{"name", "about"}], "states": {sid: {"title", "controls"}}, "steps": [{"state", "title", "action", "change", "to"?}]}` | `{"cards": [{"state", "purpose", "area", "fields": [{"name", "meaning"}], "constraints": [str], "danger": [str]}], "areas": [{"name", "summary"}]}` |
| `propose_capability(goal, context)` | Goal + known screens/transitions | a Capability (see practice.py) |
| `fix_capability(capability, failure)` | the Capability + failure (step, error, change report) | a corrected Capability |

`check_*` validate an answer's shape. A malformed answer raises `AgentError`; callers report it
and write nothing.
"""
from __future__ import annotations

from typing import Protocol


class AgentError(ValueError):
    pass


class Agent(Protocol):
    def seed(self, app: str, docs: str) -> dict: ...
    def triage(self, goal: str, items: list) -> dict: ...
    def describe(self, episode: dict) -> dict: ...
    def propose_capability(self, goal: str, context: dict) -> dict: ...
    def fix_capability(self, capability: dict, failure: dict) -> dict: ...


def _need(cond, msg):
    if not cond:
        raise AgentError(msg)


def _strs(x, what):
    _need(isinstance(x, list) and all(isinstance(s, str) for s in x), f"{what} must be a list of strings")


def check_describe(ans) -> dict:
    _need(isinstance(ans, dict), "describe: answer is not an object")
    cards = ans.get("cards", [])
    _need(isinstance(cards, list), "describe: cards must be a list")
    for c in cards:
        _need(isinstance(c, dict) and isinstance(c.get("state"), str), "describe: each card needs a state id")
        _need(isinstance(c.get("purpose", ""), str) and isinstance(c.get("area", ""), str), "describe: purpose/area must be text")
        fields = c.get("fields", [])
        _need(isinstance(fields, list) and all(isinstance(f, dict) and isinstance(f.get("name"), str) for f in fields),
              "describe: fields must be [{name, meaning}]")
        for k in ("constraints", "danger"):
            _strs(c.get(k, []), f"describe: {k}")
    areas = ans.get("areas", [])
    _need(isinstance(areas, list) and all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in areas),
          "describe: areas must be [{name, summary}]")
    return ans


def check_triage(ans, ids) -> dict:
    _need(isinstance(ans, dict), "triage: answer is not an object")
    rank, skip = ans.get("rank", []), ans.get("skip", [])
    _need(isinstance(rank, list) and all(isinstance(i, str) for i in rank), "triage: rank must be a list of ids")
    _need(isinstance(skip, list) and all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in skip),
          "triage: skip must be [{id, reason}]")
    unknown = [i for i in rank + [s["id"] for s in skip] if i not in ids]
    _need(not unknown, f"triage: unknown item ids {unknown[:3]}")
    return ans


def check_seed(ans) -> dict:
    _need(isinstance(ans, dict), "seed: answer is not an object")
    _need(isinstance(ans.get("purpose", ""), str), "seed: purpose must be text")
    areas = ans.get("areas", [])
    _need(isinstance(areas, list) and all(isinstance(a, dict) and isinstance(a.get("name"), str) for a in areas),
          "seed: areas must be [{name, open_when}]")
    terms = ans.get("terms", [])
    _need(isinstance(terms, list) and all(isinstance(t, dict) and isinstance(t.get("term"), str) for t in terms),
          "seed: terms must be [{term, meaning}]")
    _strs(ans.get("goals", []), "seed: goals")
    return ans


def check_capability(ans) -> dict:
    _need(isinstance(ans, dict), "capability: answer is not an object")
    _need(isinstance(ans.get("name"), str) and ans["name"].strip(), "capability: name is required")
    steps = ans.get("steps")
    _need(isinstance(steps, list) and steps and all(isinstance(s, dict) and isinstance(s.get("do"), str) for s in steps),
          "capability: steps must be a non-empty list of {do, ...}")
    post = ans.get("postcondition")
    _need(isinstance(post, list) and post and all(isinstance(p, dict) and isinstance(p.get("target"), str) for p in post),
          "capability: postcondition must be a non-empty list of {target, state}")
    _need(any(p.get("state", "exists") == "exists" for p in post),
          "capability: the postcondition must show the result (one target with state exists), "
          "not only that a window closed")
    _need(isinstance(ans.get("params", {}), dict), "capability: params must be an object")
    _strs(ans.get("preconditions", []), "capability: preconditions")
    return ans
