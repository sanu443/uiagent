"""UI Automation at its COM boundary: elements that answer only what a CacheRequest fetched, behind `snapshot` and
whatever reads through it. `install(monkeypatch, read)`: `read()` gives the top-level elements of one FindAll."""
import comtypes

from uiagent import _uia, snapshot
from uiagent._uia import P

TYPES = {role: i for i, role in _uia.CONTROL_TYPES.items()}


def broken(text="gone"):
    return comtypes.COMError(-2147220991, text, (None, None, None, 0, None))


class Rect:
    def __init__(self, left, top, right, bottom):
        self.left, self.top, self.right, self.bottom = left, top, right, bottom


class Array(list):
    Length = property(len)

    def GetElement(self, i):
        return self[i]


class Element:
    """`patterns`: UIA's own names ("Value"); other keywords are the property names of `_uia.P`."""

    def __init__(self, role, name="", *children, patterns=(), rect=(0, 0, 10, 10), unreadable=False, rid=None, **props):
        self.children, self.rect, self.unreadable, self.patterns = list(children), rect, unreadable, patterns
        self.props = {P["control_type"]: TYPES.get(role, role), P["name"]: name, P["runtime_id"]: rid or (42, id(self)),
                      P["pid"]: 7, P["enabled"]: True, **{P[k]: v for k, v in props.items()}}
        self.props.update({_uia.ALL_PATTERNS[p]: True for p in patterns})

    CachedBoundingRectangle = property(lambda self: Rect(*self.rect))

    def GetCachedPropertyValue(self, pid):
        return self.props.get(pid)

    def GetCachedChildren(self):
        if self.unreadable:
            raise broken()
        return Array(self.children) if self.children else None

    def BuildUpdatedCache(self, _):
        return self


def install(monkeypatch, read):
    class Uia:
        ControlViewCondition = None

        def CreatePropertyCondition(self, *_):
            return None

        def GetRootElement(self):
            return self

        def FindAllBuildCache(self, *_):
            return Array(read())
    monkeypatch.setattr(snapshot, "uia", Uia)
    monkeypatch.setattr(_uia, "cache_request", lambda *a, **kw: None)
    monkeypatch.setattr(snapshot, "process_name", lambda pid: "demo.exe")
