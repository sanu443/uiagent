"""A stub Agent: canned answers, and a record of every call and its input."""
from __future__ import annotations


class StubAgent:
    def __init__(self, describe=None, triage=None, seed=None, propose=None, fix=None, tokens=10):
        self._describe, self._triage, self._seed = describe, triage, seed
        self._propose, self._fix = propose, fix
        self.tokens = tokens
        self.calls: list = []          # (kind, input)

    def _ans(self, fn, *args):
        out = dict(fn(*args)) if fn else {}
        out.setdefault("tokens", self.tokens)
        return out

    def describe(self, episode: dict) -> dict:
        self.calls.append(("describe", episode))
        if self._describe:
            return self._ans(self._describe, episode)
        cards = [{"state": sid, "purpose": f"purpose of {s['title']}", "area": "Projects",
                  "fields": [{"name": c["label"], "meaning": f"the {c['label']}"} for c in s["controls"]
                             if c["role"] == "edit"],
                  "danger": ["Finish creates it"] if any(c["label"] == "Finish" for c in s["controls"]) else []}
                 for sid, s in episode["states"].items()]
        return {"cards": cards, "areas": [{"name": "Projects", "summary": "create and manage projects"}],
                "tokens": self.tokens}

    def triage(self, goal: str, items: list) -> dict:
        self.calls.append(("triage", {"goal": goal, "items": items}))
        return self._ans(self._triage, goal, items) if self._triage else {"rank": [i["id"] for i in items], "skip": [],
                                                                         "tokens": self.tokens}

    def seed(self, app: str, docs: str) -> dict:
        self.calls.append(("seed", {"app": app, "docs": docs}))
        return self._ans(self._seed, app, docs)

    def propose_capability(self, goal: str, context: dict) -> dict:
        self.calls.append(("propose", {"goal": goal, "context": context}))
        return self._ans(self._propose, goal, context)

    def fix_capability(self, capability: dict, failure: dict) -> dict:
        self.calls.append(("fix", {"capability": capability, "failure": failure}))
        return self._ans(self._fix, capability, failure)

    def kinds(self) -> list:
        return [k for k, _ in self.calls]
