"""Element actions on top of pywinauto's UIA wrappers.

Pattern first (silent: no mouse, no keyboard, no focus change), then, only if the
input policy allows it, keyboard or mouse. Every function returns the method that
actually worked so callers and recipes can see when an action was not silent.

Input policy, from least to most intrusive:
  "no-input": UIA patterns and window messages only (default). Its old name "headless" is still read.
  "keyboard": may bring the target window to the front and send keystrokes.
  "mouse":    may also click at an element's centre (taken from the UIA tree,
              never from a screenshot). Off unless explicitly enabled.
"""
from __future__ import annotations

import os
import threading
import time

import comtypes

from . import _uia, filedialog, inputs
from .model import Node

POLICIES = ("no-input", "keyboard", "mouse")


class ActionError(RuntimeError):
    pass


class PolicyRefused(ActionError, PermissionError):
    """The input policy (or this PC's cap) refused the action before anything touched the app."""


def still_disabled(what: str, seconds: float) -> str:
    """The error for a control or menu item that was there but stayed disabled for as long as it was waited for; the same
    words for `ui_act` and a Script step."""
    return (f"{what} was found but is still disabled after {seconds:.1f} s; nothing was sent. Do first what enables it in "
            "the app, or give it more time (timeout)")


def policy_name(value) -> str:
    """The input policy `value` names, as it is shown: any case, and `headless` (the old name) for `no-input`. Every reader
    of a policy goes through here. PolicyRefused when nobody knows it."""
    name = str(value).strip().lower()
    name = "no-input" if name == "headless" else name
    if name not in POLICIES:
        raise PolicyRefused(f"unknown input policy {value!r}; one of: {', '.join(POLICIES)}")
    return name


def lower_cap(*caps: str) -> str:
    """The strictest of some UIAGENT_MAX_POLICY values, as it was written; "" when none is set. One that nobody knows
    counts as the strictest: a typing error must not allow the mouse."""
    def rank(cap):
        try:
            return POLICIES.index(policy_name(cap))
        except PolicyRefused:
            return -1
    return min((c.strip() for c in caps if c.strip()), key=rank, default="")


def allows(policy: str, level: str) -> bool:
    return POLICIES.index(policy_name(policy)) >= POLICIES.index(level)


NO_INPUT_WAY = "Use a way that needs no input (UIA patterns; type/keys post window messages)"


def check_cap(policy: str) -> str:
    """The name of `policy`, unless nobody knows it, it is above this PC's cap (env UIAGENT_MAX_POLICY) or it can't work
    on the hidden desktop: then PolicyRefused, nothing touched."""
    policy = policy_name(policy)
    if policy == "no-input":
        return policy
    from . import background as B
    if B.hidden():
        raise PolicyRefused(f"input policy {policy!r} can't work on the hidden desktop: Windows gives the mouse and "
                            f"keyboard to the desktop on screen only. {NO_INPUT_WAY}")
    cap = os.environ.get("UIAGENT_MAX_POLICY", "").strip()
    if cap:
        try:
            cap = policy_name(cap)
        except PolicyRefused as e:
            raise PolicyRefused(f"input policy {policy!r} is not allowed on this PC: UIAGENT_MAX_POLICY is set to an {e}. "
                                f"Until that is corrected only no-input is allowed. {NO_INPUT_WAY}") from None
        if not allows(cap, policy):
            raise PolicyRefused(f"input policy {policy!r} is not allowed on this PC (UIAGENT_MAX_POLICY={cap}). "
                                f"{NO_INPUT_WAY}")
    return policy


def _need(policy: str, level: str, what: str):
    if not allows(policy, level):
        raise PolicyRefused(f"{what} needs input policy '{level}' (current: '{policy_name(policy)}'): "
                            f"this element offers no way without input.")


def W(n: Node):
    """pywinauto wrapper for a snapshot node."""
    if n.element is None:
        raise ActionError("node has no live element")
    return _uia.wrap(n.element)


def _legacy(w):
    """The element's LegacyIAccessible pattern. pywinauto 0.6.9's wrapper has no `iface_legacy_iaccessible`, so it
    is fetched from the element (raises comtypes.COMError when the element has none)."""
    iface = getattr(w, "iface_legacy_iaccessible", None)
    if iface is not None:
        return iface
    import comtypes.gen.UIAutomationClient as UIA
    pat = w.element_info.element.GetCurrentPattern(UIA.UIA_LegacyIAccessiblePatternId)
    if not pat:
        raise comtypes.COMError(-2147467262, "no LegacyIAccessible pattern", (None, None, None, None, None))
    return pat.QueryInterface(UIA.IUIAutomationLegacyIAccessiblePattern)


def _call_with_timeout(fn, timeout: float):
    """Run a (possibly blocking) pattern call in an MTA worker.

    Win32/SWT providers sometimes return from Invoke only after the modal dialog
    (or menu loop) the call opened is closed; the agent must not hang on that.
    Returns (finished, error).
    """
    box = {}

    def run():
        try:
            _uia.uia()  # joins the MTA
            fn()
        except Exception as e:  # noqa: BLE001
            box["err"] = e

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(timeout)
    return (not t.is_alive()), box.get("err")


BUSY = " (the app was still busy with it when the wait ended, as when it opens or closes a dialog: see what changed)"


def _pattern_call(name: str, fn, timeout: float = 1.5) -> str:
    """`fn` through `_call_with_timeout`: its error is raised, a call still blocked is reported, not waited for."""
    done, err = _call_with_timeout(fn, timeout)
    if err is not None:
        raise err
    return name if done else name + BUSY


def _busy_after_post(n: Node, timeout: float) -> str:
    """`BUSY` when the app answers no message for `timeout` seconds after a posted press (its handler blocks it), as
    `_pattern_call` finds out by waiting; "" as soon as it answers."""
    time.sleep(0.05)                            # a moment to take the press: a sent message overtakes a posted one
    return BUSY if n.pid and _uia.not_answering(n.pid, timeout) else ""


def _top_hwnd(n: Node) -> int:
    for a in [n, *n.ancestors()]:
        if a.hwnd:
            return inputs.toplevel_of(a.hwnd)
    return 0


def _focus_window_of(n: Node):
    if not inputs.foreground(_top_hwnd(n)):
        raise ActionError("could not bring the target window to the foreground for physical input")


def physical_click(n: Node, button="left", double=False, policy: str = "mouse") -> str:
    _need(policy, "mouse", "a physical mouse click")
    _focus_window_of(n)
    l, t, r, b = n.rect
    if r <= l or b <= t:
        raise ActionError(f"element has no on-screen area: {n.line(False)}")
    inputs.click_at((l + r) // 2, (t + b) // 2, button=button, double=double)
    return "input:mouse"


def _expanded_now(n: Node) -> bool:
    try:
        return W(n).iface_expand_collapse.CurrentExpandCollapseState in (1, 2)
    except (comtypes.COMError, _uia.NoPatternInterfaceError, ActionError):
        return False


def _wait_expanded(n: Node, secs: float = 0.8) -> bool:
    end = time.time() + secs
    while time.time() < end:
        if _expanded_now(n):
            return True
        time.sleep(0.08)
    return False


def is_menubar_item(n: Node) -> bool:
    return (n.role == "menuitem" and n.parent is not None and n.parent.role == "menubar"
            and n.parent.aid != "SystemMenuBar")


def _mnemonic(n: Node) -> str:
    if n.access_key and "+" in n.access_key:
        k = n.access_key.split("+")[-1].strip()
        if len(k) == 1:
            return k
    name = n.name.replace("&&", "")
    if "&" in name:
        j = name.index("&")
        return name[j + 1: j + 2]
    return ""


def open_menubar_item(n: Node, policy: str) -> str:
    """Show a menu-bar menu on screen (keyboard policy). Under no-input use
    the native menu channel (nativemenu) instead, which never shows the menu."""
    if n.expand == "expanded":
        return "already open"
    _need(policy, "keyboard", "opening a menu-bar menu on screen")
    hwnd = _top_hwnd(n)
    key = _mnemonic(n)
    if hwnd and key:
        inputs.foreground(hwnd)
        inputs.user32.PostMessageW(hwnd, 0x0112, 0xF100, ord(key.lower()))  # WM_SYSCOMMAND, SC_KEYMENU
        if _wait_expanded(n):
            return "sc_keymenu"
    return physical_click(n, policy=policy)


def open_drawn_menu(n: Node, policy: str) -> str:
    """Open a menu-bar item of a menu the app draws itself (no HMENU): its UIA pattern needs no focus or keyboard
    (WPF: Expand, WinForms MenuStrip: Invoke); keys or mouse only if that fails and the policy allows them."""
    try:
        if "expand" in n.patterns:
            return open_submenu(n, "no-input")
        if "invoke" in n.patterns:
            return _pattern_call("invoke", W(n).invoke)
    except (ActionError, comtypes.COMError, _uia.NoPatternInterfaceError):
        pass
    return open_menubar_item(n, policy)


def open_submenu(n: Node, policy: str) -> str:
    if n.expand == "expanded":
        return "already open"
    done, err = _call_with_timeout(lambda: W(n).expand(), 1.0)
    # A call still running is a slow provider, not a failure: WinUI 3 menus (Windows 11 Notepad) return from
    # Expand only after about 2 s, when the flyout is open. Give it time instead of falling back to input.
    if not err and _wait_expanded(n, 0.4 if done else 3.0):
        return "expand"
    _need(policy, "keyboard", "opening a submenu on screen")
    try:
        W(n).iface_selection_item.Select()
    except Exception:  # noqa: BLE001
        pass
    inputs.keys("right")
    if _wait_expanded(n, 0.6):
        return "input:keyboard(right)"
    if allows(policy, "mouse"):
        physical_click(n, policy=policy)
        if _wait_expanded(n, 0.6):
            return "input:mouse"
    raise ActionError("could not open the submenu")


def click(n: Node, timeout: float = 1.5, policy: str = "no-input", message: bool = False, shown=None) -> str:
    """`message`: a control that no accessibility action can click gets a click posted to its own window (`clickmsg`)
    before the mouse is considered (`shown`: see there)."""
    p = set(n.patterns)
    if is_menubar_item(n):
        return open_menubar_item(n, policy)
    if n.role == "menuitem" and "expand" in p and n.expand in ("collapsed", "partial"):
        return open_submenu(n, policy)
    if "invoke" in p:
        from . import clickmsg
        how = clickmsg.press(n)                 # WinForms: an Invoke would hold up every read while a dialog is open
        if how:
            return how + _busy_after_post(n, timeout)
    w = W(n)
    attempts = []
    if "invoke" in p:
        attempts.append(("invoke", w.invoke))
    if "toggle" in p:
        attempts.append(("toggle", lambda: w.iface_toggle.Toggle()))
    if "select" in p and n.role in ("listitem", "treeitem", "tabitem", "radio", "dataitem"):
        attempts.append(("select", lambda: w.iface_selection_item.Select()))
    if "expand" in p and n.role in ("combobox", "splitbutton", "treeitem"):
        def _ec():
            if w.iface_expand_collapse.CurrentExpandCollapseState == 1:
                w.collapse()
            else:
                w.expand()
        attempts.append(("expand", _ec))
    if "legacy" in p and n.legacy_action:
        attempts.append(("legacy:default_action", lambda: _legacy(w).DoDefaultAction()))
    errors = []
    for name, fn in attempts:
        done, err = _call_with_timeout(fn, timeout)
        if not done:
            return name + BUSY
        if err is None:
            return name
        errors.append(f"{name}: {err}")
    if message:
        from . import clickmsg
        try:
            return clickmsg.click(n, shown=shown)
        except clickmsg.Blocked as e:           # the mouse would not get through either
            raise ActionError(f"{n.line()} was not clicked: {e}") from None
        except clickmsg.ClickMessageError as e:
            errors = [*(errors or ["it exposes no actionable pattern"]), f"no click was sent to its window: {e}"]
    if allows(policy, "mouse"):
        return physical_click(n, policy=policy)
    raise ActionError("no UIA pattern could click this element ("
                      + "; ".join(errors or ["it exposes no actionable pattern"])
                      + "). Try a keyboard shortcut, the native menu, or input policy 'mouse'.")


def set_value(n: Node, text: str, policy: str = "no-input") -> str:
    how = filedialog.set_name(n, text)          # a file dialog ignores the pattern and saves under its own name
    if how:
        return how
    w = W(n)
    errors = []
    if "value" in n.patterns:
        try:
            w.iface_value.SetValue(text)
            return "value"
        except (comtypes.COMError, _uia.NoPatternInterfaceError) as e:
            errors.append(f"value: {e}")
    if "legacy" in n.patterns:
        try:
            _legacy(w).SetValue(text)
            return "legacy:set_value"
        except comtypes.COMError as e:
            errors.append(f"legacy: {e}")
    _need(policy, "keyboard", "typing into an element without ValuePattern ("
          + "; ".join(errors or ["no value pattern"]) + ")")
    focus(n)
    _focus_window_of(n)
    inputs.keys("ctrl+a delete")
    inputs.type_text(text)
    return "input:keyboard"


def toggle(n: Node, want: str | None = None, policy: str = "no-input") -> str:
    if "toggle" not in n.patterns:
        return click(n, policy=policy)
    tp = W(n).iface_toggle
    states = {0: "off", 1: "on", 2: "mixed"}
    if want is None:
        return _pattern_call("toggle", tp.Toggle)
    for _ in range(3):
        if states.get(tp.CurrentToggleState) == want:
            return "toggle"
        how = _pattern_call("toggle", tp.Toggle)
        if how != "toggle":
            return how
        time.sleep(0.05)
    if states.get(tp.CurrentToggleState) == want:
        return "toggle"
    raise ActionError(f"could not reach toggle state {want}")


def expand(n: Node, open_: bool = True, policy: str = "no-input") -> str:
    if open_ and n.role == "menuitem":
        return open_menubar_item(n, policy) if is_menubar_item(n) else open_submenu(n, policy)
    if "expand" not in n.patterns:
        raise ActionError("element does not support expand/collapse")
    w = W(n)
    done, err = _call_with_timeout(w.expand if open_ else w.collapse, 1.5)
    if err:
        raise ActionError(str(err))
    if open_ and done and not _wait_expanded(n, 0.5):
        if allows(policy, "mouse"):
            return physical_click(n, policy=policy) + " (Expand had no effect)"
        raise ActionError("Expand was accepted but the element did not expand")
    return "expand" if open_ else "collapse"


def select(n: Node, policy: str = "no-input") -> str:
    if "select" not in n.patterns:
        return click(n, policy=policy)
    return _pattern_call("select", W(n).iface_selection_item.Select)


def select_option(n: Node, option: str, policy: str = "no-input") -> str:
    """Pick a combobox/list option by text, using pywinauto's ComboBox/ListBox logic."""
    w = W(n)
    if n.role == "combobox":
        if allows(policy, "mouse"):
            w.select(option)  # pywinauto's full routine (may fall back to click_input)
            return "pywinauto:combobox.select"
        # no-input subset of the same routine: expand, select the item by pattern, collapse
        try:
            w.expand()
        except Exception:  # noqa: BLE001
            pass
        try:
            try:
                w._select(option)
            except Exception:  # noqa: BLE001
                lists = w.children(control_type="List")
                if not lists:
                    raise
                item = lists[0].children(title=option)
                if not item:
                    raise ActionError(f"no option {option!r}; options: {lists[0].texts()[:30]}")
                try:
                    item[0].iface_selection_item.Select()
                except Exception:  # noqa: BLE001
                    item[0].invoke()
        finally:
            try:
                w.collapse()
            except Exception:  # noqa: BLE001
                pass
        return "select_option"
    if hasattr(w, "select"):
        w.select(option)
        return "pywinauto:select"
    raise ActionError(f"{n.role} does not support picking an option")


def focus(n: Node) -> str:
    try:
        n.element.SetFocus()
        return "focus"
    except comtypes.COMError as e:
        raise ActionError(f"SetFocus failed: {e}")


def scroll_into_view(n: Node) -> str:
    try:
        W(n).iface_scroll_item.ScrollIntoView()
    except _uia.NoPatternInterfaceError:
        raise ActionError("element does not support ScrollItem")
    return "scroll_item"


def set_range(n: Node, value: float) -> str:
    try:
        W(n).iface_range_value.SetValue(float(value))
    except _uia.NoPatternInterfaceError:
        raise ActionError("element does not support RangeValue")
    return "range"


def close_window(n: Node) -> str:
    w = W(n)
    try:
        iface = w.iface_window
    except _uia.NoPatternInterfaceError:
        raise ActionError("close works on windows and dialogs only; for a tab or view use its Close button, a menu or context_menu")
    done, err = _call_with_timeout(iface.Close, 3.0)
    if err:
        raise ActionError(str(err))
    return "window:close"


def read_text(n: Node) -> str:
    """Full text of an element: TextPattern document, else value, else name."""
    if n.element is not None:
        w = W(n)
        if "text" in n.patterns:
            try:
                return w.iface_text.DocumentRange.GetText(-1)
            except (comtypes.COMError, _uia.NoPatternInterfaceError):
                pass
        if "value" in n.patterns:
            try:
                return w.iface_value.CurrentValue
            except (comtypes.COMError, _uia.NoPatternInterfaceError):
                pass
    return n.value if n.value else n.name


def keys(n: Node | None, spec: str, policy: str = "keyboard") -> str:
    _need(policy, "keyboard", "sending keystrokes")
    if n is not None:
        try:
            n.element.SetFocus()
        except comtypes.COMError:
            pass
        _focus_window_of(n)
    inputs.keys(spec)
    return "input:keyboard"


def type_text(n: Node | None, text: str, policy: str = "keyboard") -> str:
    _need(policy, "keyboard", "typing keystrokes")
    if n is not None:
        try:
            n.element.SetFocus()
        except comtypes.COMError:
            pass
        _focus_window_of(n)
    inputs.type_text(text)
    return "input:keyboard"


def settle(seconds: float = 0.25):
    time.sleep(seconds)
