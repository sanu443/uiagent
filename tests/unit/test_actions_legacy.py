"""The LegacyIAccessible fallback of set_value/click on the pywinauto this project pins (0.6.9), whose wrapper
has no `iface_legacy_iaccessible`: the pattern is fetched from the element instead (found in ticket 06, where
an Eclipse edit without a working ValuePattern crashed the step with an AttributeError)."""
import comtypes

from uiagent import actions as A
from uiagent.model import Node


class Legacy:
    def __init__(self):
        self.calls = []

    def QueryInterface(self, cls):
        return self

    def SetValue(self, text):
        self.calls.append(("set", text))

    def DoDefaultAction(self):
        self.calls.append(("default",))


class Element:
    def __init__(self, legacy):
        self.legacy = legacy

    def GetCurrentPattern(self, pid):
        return self.legacy


class Wrapper:
    """pywinauto 0.6.9's UIAWrapper: a ValuePattern that refuses, no iface_legacy_iaccessible attribute."""

    def __init__(self, legacy):
        self.element_info = type("Info", (), {"element": Element(legacy)})()

    @property
    def iface_value(self):
        class V:
            def SetValue(self, text):
                raise comtypes.COMError(-2147220992, "read-only", (None, None, None, None, None))
        return V()


def test_set_value_falls_back_to_legacy_iaccessible(monkeypatch):
    legacy = Legacy()
    monkeypatch.setattr(A, "W", lambda n: Wrapper(legacy))
    n = Node(role="edit", name="Location:", patterns=("value", "legacy"))
    assert A.set_value(n, "C:/x") == "legacy:set_value" and legacy.calls == [("set", "C:/x")]


def test_click_uses_the_legacy_default_action(monkeypatch):
    legacy = Legacy()
    monkeypatch.setattr(A, "W", lambda n: Wrapper(legacy))
    n = Node(role="hyperlink", name="Create", patterns=("legacy",), legacy_action="Click")
    assert A.click(n) == "legacy:default_action" and legacy.calls == [("default",)]
