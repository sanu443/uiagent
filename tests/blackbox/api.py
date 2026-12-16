"""The black-box suite's HTTP client of the engine's API, standard library only (never imports uiagent). It follows the
contract in AGENT_MANUAL.md and docs/api.md: JSON bodies, `X-Studio: 1` on every request, Host 127.0.0.1, no proxy; an
event stream is `data: <JSON>` frames, one of them `done` (or `exit`), followed only by a failed Test run's `repair`. Every call asserts its HTTP status the way
`Box.run` asserts an exit code, and goes to the Box's `commands.log`. Guide: docs/blackbox-tests.md."""
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlencode

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open      # a local server: never a proxy
ENDS = ("done", "exit")                                                         # the last event of every stream


@dataclass
class Run:
    """What a Script run gave: `status` (200 when it ran), its `events` (types: status, start, step, done, repair for a
    step-list Script; line, step, exit for a Python Script or a file), its ended `operation`, or, when it did not run,
    the error or question `body`."""
    status: int
    events: list = field(default_factory=list)
    body: dict = None
    operation: dict = None      # its operation once ended: {id, kind, state, result, ...}

    @property
    def done(self) -> dict:
        """The `done` (step list) or `exit` (Python) event."""
        return next(e for e in reversed(self.events) if e["type"] in ENDS)

    def of(self, kind: str) -> list:
        return [e for e in self.events if e["type"] == kind]


class Api:
    """The engine at `url`. Paths are written whole (`f"/api/apps/{app}/scripts"`); `ok` is the HTTP status wanted
    (None: any). JSON answers come back parsed; an error's body too (`{"error", ...}`, a question's `asks`, ...)."""

    def __init__(self, url: str, log: Path = None, timeout: float = 300):
        self.url, self.log, self.timeout = url.rstrip("/"), log, timeout

    def get(self, path, ok=200, query=None, **kw):
        return self.call("GET", path, ok=ok, query=query, **kw)

    def post(self, path, body=None, ok=200, query=None, **kw):
        return self.call("POST", path, {} if body is None else body, ok=ok, query=query, **kw)

    def delete(self, path, ok=200, query=None, **kw):
        return self.call("DELETE", path, ok=ok, query=query, **kw)

    def call(self, method, path, body=None, ok=200, query=None, data: bytes = None, raw=False, headers=None, timeout=None):
        """One request. `body`: JSON; `data`: bytes sent as they are (a zip); `raw`: return the answer's bytes."""
        status, answer, _ = self._send(method, path, body, query, data, headers, timeout)
        if raw and status < 400:
            return answer
        out = self._parse(answer)
        self._check(method, path, status, ok, out)
        return out

    def stream(self, method, path, body=None, ok=200, query=None, timeout=600) -> list:
        """A route that answers with an event stream: its events, read until the server closes it. A stream that closes
        without a `done` / `exit` event fails the test. An answer that is not a stream (a 4xx) is returned as its body
        when `ok` wants that status."""
        t = time.monotonic()
        req = self._request(method, path, body if body is not None or method == "GET" else {}, query, None,
                            {"Accept": "text/event-stream"})
        try:
            resp = _open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            out = self._parse(e.read())
            self._write(method, path, e.code, t, out)
            self._check(method, path, e.code, ok, out)
            return out
        events = []
        with resp:
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("data: "):
                    events.append(json.loads(line[6:]))
        self._write(method, path, resp.status, t, events[-3:])
        self._check(method, path, resp.status, ok, events)
        assert any(e.get("type") in ENDS for e in events), f"{method} {path}: the stream ended without done/exit: {events[-5:]}"
        return events

    def events(self, method, path, body=None, query=None, timeout=None):
        """A route's event stream, one event at a time as it comes (the Witness reads a watch live with it); ends when
        the server closes the stream. A 4xx fails."""
        t = time.monotonic()
        req = self._request(method, path, body if body is not None or method == "GET" else {}, query, None,
                            {"Accept": "text/event-stream"})
        n = 0
        try:
            resp = _open(req, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as e:
            out = self._parse(e.read())
            self._write(method, path, e.code, t, out)
            self._check(method, path, e.code, 200, out)
        with resp:
            for raw in resp:
                line = raw.decode("utf-8").rstrip("\r\n")
                if line.startswith("data: "):
                    n += 1
                    yield json.loads(line[6:])
        self._write(method, path, resp.status, t, f"{n} events")

    # -- Script runs: one place, so that a change of how a run is started stays here -------------------------------
    # A run is a long operation of the engine: started with `wait: false` ({id} at once, or the 4xx that stopped it before
    # anything ran), then its events read by id from `GET /api/operations/<id>/events`, live until it ends.
    def run_script(self, app: str, sid: str, ok=200, **body) -> Run:
        """Run a step-list Script (`POST /api/apps/<app>/scripts/<sid>/run`, its body's fields as keywords: values,
        set, published, test, confirm, new_instance, ...); waits for its end."""
        return self._run(f"/api/apps/{app}/scripts/{sid}/run", body, ok)

    def run_python(self, app: str, path: str, params: dict = None, ok=200, **body) -> Run:
        """Run a Python Script of the app (`POST /api/apps/<app>/script/run`); waits for its `exit`."""
        return self._run(f"/api/apps/{app}/script/run", {"path": path, "params": params or {}, **body}, ok)

    def run_file(self, command: str, target, ok=200, **body) -> Run:
        """Run a Script file as `test`, `run-script` or `run-py` would (`POST /api/runs`); waits for its `exit`."""
        return self._run("/api/runs", {"command": command, "target": str(target), **body}, ok)

    def _run(self, path, body, ok) -> Run:
        started = self.post(path, {**body, "wait": False}, ok=ok)
        if ok != 200:
            return Run(ok, body=started)
        assert "id" in started, f"POST {path}: no operation id: {started}"
        events = self.stream("GET", f"/api/operations/{started['id']}/events")
        return Run(200, events, operation=self.get(f"/api/operations/{started['id']}"))

    # -- the wire ------------------------------------------------------------------------------------------------
    def _request(self, method, path, body, query, data, headers):
        url = self.url + path + (("?" + urlencode({k: v for k, v in query.items() if v is not None})) if query else "")
        h = {"X-Studio": "1", **(headers or {})}
        if data is not None:
            h["Content-Type"] = "application/zip"
        elif body is not None:
            data = json.dumps(body).encode("utf-8")
            h["Content-Type"] = "application/json"
        return urllib.request.Request(url, data=data, method=method, headers=h)

    def _send(self, method, path, body, query, data, headers, timeout):
        t = time.monotonic()
        req = self._request(method, path, body, query, data, headers)
        try:
            with _open(req, timeout=timeout or self.timeout) as resp:
                status, answer, h = resp.status, resp.read(), resp.headers
        except urllib.error.HTTPError as e:
            status, answer, h = e.code, e.read(), e.headers
        self._write(method, path, status, t, answer[:2000] if isinstance(answer, bytes) else answer)
        return status, answer, h

    @staticmethod
    def _parse(answer: bytes):
        try:
            return json.loads(answer.decode("utf-8")) if answer else None
        except ValueError:
            return {"error": answer.decode("utf-8", "replace")}

    @staticmethod
    def _check(method, path, status, ok, out):
        assert ok is None or status == ok, f"HTTP {status}, wanted {ok}: {method} {path}\n{json.dumps(out)[:3000]}"

    def _write(self, method, path, status, t, what):
        if not self.log:
            return
        if isinstance(what, bytes):
            what = what.decode("utf-8", "replace")
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(f"HTTP {method} {path}\n-> {status} in {time.monotonic() - t:.2f} s\n{str(what)[-2000:]}\n")
