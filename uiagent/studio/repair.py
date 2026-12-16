"""Test runs and repair (ticket 16): where a Test run acts, a failed run handed to the agent, and the rule that a
repaired Script stays a draft until a run passes.

- `test_body(a, body)`: a run with `test: true` uses the playground Project (projects.py) when the app has one;
  without one it raises `projects.Ask` (409 `no_playground` with a warning) unless `confirm_real: true`. A Test run
  the Author points at a real Project (`project` not the playground: "Run on" from a Project page) stays there
  and raises `Ask` (409 `real_project` with a warning) unless `confirm_real: true`.
- `failure(rec)`: a failed run record as the text the agent gets: the step, what was expected, what was found, the
  values. `seed(a, chat, rec)` stores it on a Script chat as `pending` (and `repair: <run id>`); the next chat turn
  with an empty message sends it (`take_pending`). A failed Test run seeds the Script's most recent chat by itself
  (`chat_for`); "Repair with agent" (`POST .../runs/<rid>/repair`) seeds a new one, or is refused when this PC has no
  App Model (`has_model`): the agent would have nothing to repair from.
- A revision the agent makes in a repair chat carries `repair` (`revision_extra`), and so does a rollback to it.
  `needs_run(a, sid)`: the current draft is such a revision and no run with the same content (`scripts.content`, in the run
  record) passed on this PC; `check_publish` refuses to publish such a revision. The revision's number proves nothing:
  run records outlive a deleted Script, and a new one may get its id.
  Once a run of a repair revision passes (`run_passed`), its chat's `repair` mark is cleared, so the chat's later
  revisions are ordinary drafts. Nothing is ever published by itself.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from . import chats as CH
from . import projects as PJ
from . import runs as R
from . import scripts as SS


def test_body(a: dict, body: dict) -> dict:
    if not body.get("test"):
        return body
    pg = PJ.playground(a)
    if pg and body.get("project") and body["project"] != pg["id"]:     # the Author chose a real Project
        if body.get("confirm_real") is not True:
            name = PJ.get(a, body["project"])["name"]
            raise PJ.Ask({"error": "a Test run on a real Project: confirm it first",
                          "real_project": {"warning": f"This Test run acts on the real Project {name}, not the "
                                                      "playground: what it saves or deletes is real."}})
        return body
    if pg:
        return {**body, "project": pg["id"]}
    if body.get("confirm_real") is not True:
        where = "its Project" if body.get("project") else "the app as it is"
        raise PJ.Ask({"error": "no playground Project: confirm the Test run on a real one",
                      "no_playground": {"warning": f"{a.get('name') or 'This app'} has no playground Project, so this "
                                                   f"Test run acts on {where}: what it saves or deletes is real."}})
    return body


def has_model(a: dict) -> bool:
    """This PC has the app's App Model (an index, a graph, knowledge or a Capability), not only Scripts."""
    root = Path(a["model_dir"])
    return any((root / f).is_file() for f in ("index.md", "graph.json", "knowledge.json")) \
        or any((root / "capabilities").glob("*.json"))


def failure(rec: dict) -> str:
    kind = "Test run" if rec.get("test") else "run"
    head = f"The {kind} of revision {rec.get('revision')} ({rec.get('at')})"
    vals = json.dumps(rec.get("values") or {}, ensure_ascii=False)
    bad = next((s for s in rec.get("steps") or [] if not s.get("ok")), None)
    if bad is None:
        what = f"{head} could not run: {rec.get('error') or 'no step failed'}."
    else:
        what = (f"{head} failed at step {bad['index'] + 1}: {bad.get('text')}\n"
                f"Expected: {bad.get('expected')}\nFound: {bad.get('found')}")
    return (f"{what}\nValues: {vals}\n\nFind the cause in the App Model or the live app, fix the Script and send the "
            "whole revised Script again in one uiagent-script block.")


def seed(a: dict, chat: dict, rec: dict) -> dict:
    chat["pending"] = failure(rec)
    chat["repair"] = rec["id"]
    return CH.save(a, chat)


def chat_for(a: dict, sid: str) -> Optional[dict]:
    """The Script's most recently used chat, or None."""
    items = CH.list_chats(a, sid)
    return CH.get(a, items[0]["id"]) if items else None


def like_last_chat(a: dict, sid: str, provider: Optional[str] = None) -> dict:
    """How a repair chat starts: provider, model and background of the Script's last chat, so that whoever wrote the
    Script repairs it. With another `provider` the model is that provider's setting."""
    last = chat_for(a, sid) or {}
    cfg = {"provider": provider or last.get("provider"), "background": last.get("background")}
    if last.get("provider") == cfg["provider"] and last:
        cfg["model"] = last.get("model")
    return cfg


def run_passed(a: dict, sid: str, rec: dict) -> None:
    """A run passed: when it ran a repair revision, its chat's repair is done, so the chat's later revisions are
    ordinary drafts again (not held back from Publish)."""
    if not rec.get("ok") or not rec.get("revision"):
        return
    try:
        rev = SS.revision(a, sid, rec["revision"])
        chat = CH.get(a, rev["chat"]) if rev.get("repair") and rev.get("chat") else None
    except (KeyError, ValueError, PermissionError):
        return
    if chat and chat.get("repair") == rev["repair"] and rec.get("content") == SS.content(rev["script"]):
        chat.pop("repair", None)
        CH.save(a, chat)


def take_pending(chat: dict) -> str:
    return (chat.pop("pending", None) or "").strip()


def revision_extra(chat: dict) -> dict:
    return {"repair": chat["repair"]} if chat.get("repair") else {}


def _unproven(a: dict, sid: str, n) -> bool:
    """Revision n is an agent's repair and what it holds never passed a run."""
    rev = SS.revision(a, sid, n)
    if not rev.get("repair"):
        return False
    content = SS.content(rev["script"])
    return not any(r.get("ok") and r.get("content") == content for r in R.list_runs(a, sid))


def needs_run(a: dict, sid: str) -> bool:
    n = SS.get(a, sid)["revision"]
    return bool(n and _unproven(a, sid, n))


def view(a: dict, v: dict) -> dict:
    return {**v, "needs_passing_run": needs_run(a, v["id"])}


def check_publish(a: dict, sid: str, n=None) -> None:
    n = n if n not in (None, "") else SS.get(a, sid)["revision"]
    if n and _unproven(a, sid, n):
        raise ValueError(f"revision {n} is the agent's repair: it needs a passing run before it can be published")
