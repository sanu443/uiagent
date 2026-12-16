"""The apps uiagent started on the hidden desktop, through the engine (docs/background.md "Closing what a run started";
users: AGENT_MANUAL.md "The hidden desktop's apps"). The routes of `uiagent background list / close`, with the same
rules: only what uiagent started there (`background.started`), closed as a click on X would, `force` ends what stays.
An app may be in the middle of writing to a device: unless `force`, closing is refused (409 `in_use`) while a running
operation uses it (or may: one whose app is not known), a session's call on it is in flight or was given up on (504),
or it does not answer (`background.hung`). Nothing is closed then.

  GET  /api/background          -> {desktop, apps: [{pid, process, windows}]}
  POST /api/background/close    {pids?: [pid], force?: false, timeout?: 20} -> {closed: [app], open: [app]}
                                404: a pid uiagent did not start there (nothing is closed)
                                409 `in_use` {in_use: [why]}: in use, see above (answered by `force`)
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
        why = [] if b.get("force") else in_use(h, pids)
        if why:
            return h._json({"error": "not closed: " + "; ".join(why) + ". Closing it now may break what it does (a "
                                     "flash). Wait until it ended and the app answers, then close only its pid; "
                                     "force: true closes anyway", "in_use": why}, 409)
        closed, still = B.close_from_anywhere(pids, bool(b.get("force")), float(timeout))
        return h._json({"closed": closed, "open": still})
    raise KeyError(f"no such API: {method} /api/background/{'/'.join(rest)}")


def in_use(h, pids: list) -> list:
    """Why the apps `pids` (default: all of them) must not be closed now, one sentence each; [] when nothing holds them."""
    from . import jobs as J
    from . import operations as OP
    from . import relay
    targeted = {a["pid"] for a in B.started() if not pids or a["pid"] in pids}
    why = []
    for o in OP.registry(h.server).list():
        if o.running and o.kind != "watch" and (o.pid is None or o.pid in targeted):
            on = f"on pid {o.pid}" if o.pid else "on an app not known here"
            why.append(f"a {o.kind} is running {on}: {o.title!r} (operation {o.id})")
    why += [f"a job is running: {t!r}" for t in J.busy(h)]
    why += [f"session {name} is in the middle of {tool} on pid {pid}" for name, pid, tool in relay.busy() if pid in targeted]
    why += [f"pid {pid} does not answer (busy, maybe writing to a device)" for pid in B.hung(targeted)]
    return why
