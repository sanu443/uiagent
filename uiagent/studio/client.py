"""The client of Studio's HTTP API that every command uses (uiagent/commands/, studio/author.py).

A route is written as a template with `{}` for each value: `client.get("/api/apps/{}/projects", app)`. Values are
URL-quoted here. The parity test (tests/unit/test_parity.py) reads these templates from the source to know which of
the page's routes have a command, so always pass the template as a literal.

`Client(url)` talks to that server only. `Client()` uses the engine of this data folder and starts one without a
window when none is running (studio/engine.py), at the first request.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Callable, Optional
from urllib.parse import quote, urlencode

TIMEOUT = 3600          # an agent turn or a run may take many minutes


class ApiError(Exception):
    """The server's answer to a refused request: `status` and its JSON `data` (409: it asks something first)."""

    def __init__(self, status: int, data):
        self.status, self.data = status, data
        super().__init__(f"HTTP {status}: {data.get('error') if isinstance(data, dict) else data}")


class Stop(Exception):
    """Raised by an `on_event` to stop reading a stream before its end (what it read so far stands)."""


class EngineError(Exception):
    """No engine answers, it could not start, or it went away in the middle of an answer."""


# a local server: never through the PC's HTTP proxy
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class Client:
    def __init__(self, url: Optional[str] = None):
        self._url = url.rstrip("/") if url else None

    @property
    def url(self) -> str:
        if not self._url:
            from .engine import ensure
            self._url = ensure()["url"]
        return self._url

    def in_background(self) -> None:
        """Use the engine on the hidden desktop, started there when none runs; EngineError when it runs elsewhere."""
        from .engine import ask, ensure, on_hidden
        info = ask(self._url) if self._url else ensure(background=True)
        if not info:
            raise EngineError(f"the Studio engine is not reachable at {self._url}")
        self._url = on_hidden(info)["url"]

    def hidden(self) -> bool:
        """Whether the engine used so far is on the hidden desktop. Starts none and never fails."""
        from ..background import name
        from .engine import ask
        info = ask(self._url) if self._url else None
        return bool(info) and info.get("desktop") == name()

    def _open(self, method: str, route: str, args: tuple, query: Optional[dict], data: Optional[bytes],
              content_type: str = "application/json"):
        path = route.format(*(quote(str(a), safe="") for a in args))
        if query:
            path += "?" + urlencode({k: v for k, v in query.items() if v is not None})
        req = urllib.request.Request(self.url + path, data=data, method=method,
                                     headers={"Content-Type": content_type, "X-Studio": "1"})
        try:
            return _open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = {"error": raw}
            raise ApiError(e.code, payload) from None
        except OSError as e:                            # URLError is one
            raise EngineError(f"the Studio engine is not reachable at {self.url}: {getattr(e, 'reason', e)}") from None

    def get(self, route: str, *args, query: Optional[dict] = None):
        with self._open("GET", route, args, query, None) as r:
            return json.loads(r.read().decode())

    def post(self, route: str, *args, body: Optional[dict] = None):
        with self._open("POST", route, args, None, json.dumps(body or {}).encode()) as r:
            return json.loads(r.read().decode())

    def delete(self, route: str, *args, query: Optional[dict] = None):
        with self._open("DELETE", route, args, query, None) as r:
            return json.loads(r.read().decode())

    def download(self, route: str, *args, query: Optional[dict] = None) -> bytes:
        """GET a file (an export)."""
        with self._open("GET", route, args, query, None) as r:
            return r.read()

    def upload(self, route: str, *args, data: bytes, query: Optional[dict] = None):
        """POST a zip (an import)."""
        with self._open("POST", route, args, query, data, "application/zip") as r:
            return json.loads(r.read().decode())

    def stream(self, route: str, *args, body: dict, on_event: Callable[[dict], None]) -> None:
        """POST and read the events of a text/event-stream as they come (a chat turn, a run)."""
        with self._open("POST", route, args, None, json.dumps(body).encode()) as r:
            _events(r, on_event)

    def follow(self, route: str, *args, on_event: Callable[[dict], None], query: Optional[dict] = None) -> None:
        """GET and read a text/event-stream (a job's progress, a chat turn)."""
        with self._open("GET", route, args, query, None) as r:
            _events(r, on_event)


def _events(response, on_event: Callable[[dict], None]) -> None:
    ended = False
    try:
        for raw in response:
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if line.startswith("data: "):
                ev = json.loads(line[6:])
                ended = ended or ev.get("type") in ("done", "exit")
                on_event(ev)
    except Stop:
        return
    except ConnectionError:
        pass
    if not ended:                                       # every stream says its end: this one was cut off
        raise EngineError("the Studio engine went away before this was finished")
