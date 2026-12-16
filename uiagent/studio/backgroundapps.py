"""The apps uiagent started on the hidden desktop, through the engine (docs/background.md "Closing what a run started";
users: AGENT_MANUAL.md "The hidden desktop's apps"). The routes of `uiagent background list / close`, with the same
rules: only what uiagent started there (`background.started`), closed as a click on X would, `force` ends what stays.

  GET  /api/background          -> {desktop, apps: [{pid, process, windows}]}
  POST /api/background/close    {pids?: [pid], force?: false, timeout?: 20} -> {closed: [app], open: [app]}
                                404: a pid uiagent did not start there (nothing is closed)
"""
from __future__ import annotations

from .. import background as B


def _pids(b: dict) -> list:
    pids = b.get("pids") or []
    if not isinstance(pids, list) or not all(isinstance(p, int) and not isinstance(p, bool) for p in pids):
        raise ValueError(f"pids is a list of process ids (not {pids!r})")
    return pids


def route(h, method: str, rest: list, q: dict):
    if method == "GET" and rest == []:
        return h._json({"desktop": B.name(), "apps": B.started()})
    if method == "POST" and rest == ["close"]:
        b = h._body()
        pids, timeout = _pids(b), b.get("timeout", 20.0)
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout < 0:
            raise ValueError(f"timeout is a number of seconds (not {timeout!r})")
        other = B.not_started(pids)
        if other:
            raise KeyError(f"not started in the background by uiagent (or already closed): {', '.join(map(str, other))}")
        closed, still = B.close_from_anywhere(pids, bool(b.get("force")), float(timeout))
        return h._json({"closed": closed, "open": still})
    raise KeyError(f"no such API: {method} /api/background/{'/'.join(rest)}")
