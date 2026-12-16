"""The HTTP API's contract in code (docs/api.md, ADR 0005): its version and its questions.

`VERSION` is reported by `GET /api/state` and `GET /api/engine` as `api`; it changes only with a new ADR (adding routes
or fields doesn't change it). A question is a 409 whose body names what it asks by a key (`danger`, `project_open`, ...)
that also carries its data; `question` adds the two fields every question has: `asks` (that key) and `answer_with` (the
request field that answers it, None when no field does). `Handler._json` applies it to every 409, so a route only builds
its body with the key.
"""
from __future__ import annotations

from typing import NamedTuple, Optional

VERSION = 1


class Question(NamedTuple):
    answer: Optional[str]       # the request field (body, or the query for an import) that answers it
    asks: str                   # what the user decides, for docs/api.md


QUESTIONS = {
    "danger": Question("confirm", "a step the App Model marks dangerous: run it anyway (confirm: true)"),
    "project_open": Question("switch", "another or an unknown Project is open: open the target, restart, or run here"),
    "no_playground": Question("confirm_real", "a Test run with no playground Project: run on a real one"),
    "real_project": Question("confirm_real", "a Test run on a real Project: run there anyway"),
    "already_open": Question("new_instance", "the app is open on the user's desktop (use_open when user_desktop)"),
    "explore_first": Question("explore", "a session's start on an app with no App Model: explore it first (true) or not"),
    "needs_app": Question("app_path", "an imported Script's app is not registered: its exe"),
    "needs_project": Question("project_path", "an imported Project Script has no matching Project: its folder"),
    "needs_app_model": Question(None, "repair needs the App Model: import or explore it first"),
    "connected": Question("again", "Copilot is already connected: connect again"),
    "in_use": Question("force", "the engine, or an app to close, is in use (a window, work, a busy app): go on anyway"),
}


def question(body: dict) -> dict:
    """A 409 body with `asks` and `answer_with` added; one without a known question key is returned as it was."""
    key = next((k for k in QUESTIONS if body.get(k) not in (None, False)), None)
    if key is None:
        return body
    answer = "use_open" if key == "already_open" and body.get("user_desktop") else QUESTIONS[key].answer
    return {**body, "asks": key, "answer_with": answer}
