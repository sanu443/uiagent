"""Pure-Python element model: nodes, compact rendering, labels and stable selectors.

Nothing in this module touches COM, so it is fully unit-testable with fake trees.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

# How long an app's visible reaction to an action is waited for, by `ui_act`, batches, recipes and Scripts (ASSUMPTIONS A19).
REACTION_SECONDS = 2.0

# Roles that are only structure unless they carry a name/id.
WRAPPER_ROLES = {"pane", "custom", "group", "", "unknown"}
# Roles an agent would act on.
# Text areas that UIA knows only as a nameless pane without actions (Notepad++): shown all the same, and found by class,
# because the name they get is the text they hold. `type` and `ui_read` work on them.
TEXT_AREAS = {"Scintilla"}
INTERACTIVE_ROLES = {
    "button", "checkbox", "combobox", "edit", "link", "listitem", "menuitem",
    "radio", "slider", "spinner", "tabitem", "treeitem", "splitbutton",
    "dataitem", "headeritem", "document", "scrollbar",
}
TEXTLIKE_ROLES = {"text"}
LABELLED_ROLES = {"edit", "combobox", "spinner", "slider", "list", "tree", "document"}


@dataclass(eq=False)
class Node:
    role: str
    name: str = ""
    aid: str = ""
    cls: str = ""
    value: Optional[str] = None
    help: str = ""
    accel: str = ""
    access_key: str = ""
    enabled: bool = True
    focused: bool = False
    focusable: bool = False
    offscreen: bool = False
    minimized: bool = False   # top-level window is iconic (its contents still work)
    readonly: Optional[bool] = None
    toggle: Optional[str] = None        # "on" | "off" | "mixed"
    expand: Optional[str] = None        # "collapsed" | "expanded" | "partial" | None(leaf)
    selected: Optional[bool] = None
    password: bool = False
    patterns: tuple = ()
    rect: tuple = (0, 0, 0, 0)          # left, top, right, bottom (screen px)
    runtime_id: tuple = ()
    control_type: int = 0               # UIA's id behind `role`
    range_value: Optional[float] = None
    all_patterns: tuple = ()            # UIA's names of every pattern (only `snapshot.windows_as_reported` asks)
    unread: str = ""                    # why its children could not be read (same)
    pid: int = 0
    hwnd: int = 0
    framework: str = ""
    legacy_action: str = ""
    label: str = ""                     # inferred relation: the text that labels this control
    clickable: bool = False             # proved to react to a message click (GUI map); the app's own entry says nothing
    title: str = ""                     # Win32 caption of top-level windows, when it differs from name
    children: list = field(default_factory=list)
    parent: Optional["Node"] = None
    element: Any = None                 # live IUIAutomationElement (not used by pure code)
    ref: str = ""

    # ---- tree helpers -------------------------------------------------
    def add(self, child: "Node") -> "Node":
        child.parent = self
        self.children.append(child)
        return child

    def walk(self) -> Iterator["Node"]:
        stack = [self]
        while stack:
            n = stack.pop()
            yield n
            stack.extend(reversed(n.children))

    def descendants(self) -> Iterator["Node"]:
        it = self.walk()
        next(it)
        yield from it

    def ancestors(self) -> Iterator["Node"]:
        p = self.parent
        while p is not None:
            yield p
            p = p.parent

    def index_in_parent(self) -> int:
        return self.parent.children.index(self) if self.parent else 0

    @property
    def actions(self) -> list:
        acts = []
        p = set(self.patterns)
        if "invoke" in p or "legacy" in p and self.legacy_action:
            acts.append("click")
        if "toggle" in p:
            acts.append("toggle")
        if "value" in p and not self.readonly:
            acts.append("set_value")
        if "expand" in p:
            acts.append("expand" if self.expand != "expanded" else "collapse")
        if "select" in p:
            acts.append("select")
        if "range" in p:
            acts.append("set_range")
        return acts

    @property
    def shown_value(self) -> Optional[str]:
        """The value as it may be printed: never a password field's."""
        return None if self.password else self.value

    @property
    def text(self) -> str:
        """Best human-readable content: value if present, otherwise name."""
        if self.value not in (None, ""):
            return self.value
        return self.name

    def attr(self, key: str):
        if key == "name":
            return self.name
        if key in ("id", "aid", "automationid"):
            return self.aid
        if key in ("class", "cls"):
            return self.cls
        if key == "value":
            return self.value or ""
        if key == "role":
            return self.role
        if key == "help":
            return self.help
        if key == "label":
            return self.label or self.name.replace("&", "").strip().rstrip(":").strip()
        if key == "text":
            return " ".join(x for x in (self.name, self.value or "", self.label) if x)
        if key == "accel":
            return self.accel
        if key == "title":
            return self.title or self.name
        if key == "ref":
            return self.ref
        raise KeyError(key)

    def states(self) -> list:
        s = []
        if not self.enabled:
            s.append("disabled")
        if self.focused:
            s.append("focused")
        if self.toggle is not None:
            s.append("checked" if self.toggle == "on" else ("mixed" if self.toggle == "mixed" else "unchecked"))
        if self.expand in ("collapsed", "expanded", "partial"):
            s.append(self.expand)
        if self.selected:
            s.append("selected")
        if self.readonly and self.role in ("edit", "document", "combobox"):
            s.append("readonly")
        if self.offscreen:
            s.append("offscreen")
        if self.minimized:
            s.append("minimized")
        if self.password:
            s.append("password")
        return s

    @property
    def marks(self) -> list:
        """The states as shown to an agent: the app's own, plus what uiagent learned (no state of the app, so no change)."""
        return self.states() + (["clickable"] if self.clickable else [])

    @property
    def stable_aid(self) -> str:
        """AutomationId worth showing: Win32 control ids (pure digits) are not stable."""
        return "" if self.aid.isdigit() else self.aid

    def is_interesting(self) -> bool:
        if self.role not in WRAPPER_ROLES:
            return True
        return bool(self.name or self.stable_aid or self.cls in TEXT_AREAS)

    def is_interactive(self) -> bool:
        return self.role in INTERACTIVE_ROLES or self.cls in TEXT_AREAS or bool(self.actions and self.role not in WRAPPER_ROLES)

    def line(self, with_ref: bool = True, max_text: int = 80) -> str:
        """One compact line, e.g. `[e12] button "Finish" #finish {disabled}`.

        The part after the ref is itself a valid selector for this element.
        """
        parts = []
        if with_ref and self.ref:
            parts.append(f"[{self.ref}]")
        parts.append(self.role or "unknown")
        if self.name:
            parts.append(quote(clip(self.name, max_text)))
        if self.aid and not self.aid.isdigit():
            parts.append("#" + self.aid if is_simple(self.aid) else f"[id={quote(self.aid)}]")
        if self.cls in TEXT_AREAS:
            parts.append(f"[class={quote(self.cls)}]")
        if self.title and self.title != self.name:
            parts.append(f"title={quote(clip(self.title, max_text))}")
        if self.label and _label_norm(self.label) != _label_norm(self.name):
            parts.append(f"label={quote(clip(self.label, max_text))}")
        if self.value not in (None, "") and self.value != self.name and not self.password:
            parts.append(f"value={quote(clip(self.value, max_text))}")
        st = self.marks
        if st:
            parts.append("{" + ", ".join(st) + "}")
        if self.accel:
            parts.append(f"<{self.accel}>")
        return " ".join(parts)

    def to_dict(self) -> dict:
        return {
            "ref": self.ref, "role": self.role, "name": self.name, "id": self.aid,
            "class": self.cls, "value": self.shown_value, "label": self.label, "title": self.title or None,
            "states": self.marks, "actions": self.actions, "rect": list(self.rect),
        }


def clip(s: str, n: int) -> str:
    # One line per node: mark line breaks visibly (an escaped "\n" would be escaped again by quote()).
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "↵")
    return s if len(s) <= n else s[: n - 1] + "…"


def quote(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def is_simple(s: str) -> bool:
    return bool(s) and all(c.isalnum() or c in "_-.:" for c in s)


# ---------------------------------------------------------------------------
# Relations: infer labels for unnamed inputs from neighbouring static text.
# ---------------------------------------------------------------------------
def _label_norm(s: str) -> str:
    return s.replace("&", "").strip().rstrip(":").strip().lower()


def infer_labels(root: Node) -> None:
    """Relation: which static text labels an input.

    SWT/Win32 put the label as the static text right before the input; UIA often
    leaves the input's own name empty (or drops it once the field has a value), so
    the label is what keeps a selector like edit[label="Project name"] stable.
    """
    for i, n in ((i, n) for p in root.walk() for i, n in enumerate(p.children)):
        if n.label or n.role not in LABELLED_ROLES:
            continue
        sibs = n.parent.children
        for j in range(i - 1, max(-1, i - 3), -1):
            s = sibs[j]
            if s.role in TEXTLIKE_ROLES and s.name.strip():
                n.label = s.name.replace("&", "").strip().rstrip(":").strip()
                break
            if s.role in LABELLED_ROLES or s.role in ("button", "checkbox", "radio"):
                break
        if not n.label and n.name.rstrip().endswith(":"):
            n.label = n.name.replace("&", "").strip().rstrip(":").strip()


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def render(root: Node, *, max_depth: int = 50, max_nodes: int = 400,
           interactive_only: bool = False, include_offscreen: bool = False,
           collapse_wrappers: bool = True, with_ref: bool = True) -> str:
    """Render a subtree as an indented outline that is cheap for an LLM to read.

    - unnamed wrapper panes are collapsed (their children are hoisted),
    - offscreen subtrees are hidden unless asked for,
    - truncation is explicit: a `… N more` line says how to dig deeper.
    """
    out: list = []
    budget = [max_nodes]

    def visible(n: Node) -> bool:
        return include_offscreen or not n.offscreen

    def keep(n: Node) -> bool:
        if not visible(n):
            return False
        if interactive_only:
            return n.is_interactive() or n.clickable or (n.role not in WRAPPER_ROLES and bool(n.name or n.stable_aid)
                                          and n.role in ("window", "tab", "toolbar", "menubar", "menu", "tree", "list", "group", "table"))
        if collapse_wrappers and not n.is_interesting():
            return False
        return True

    def emit(n: Node, depth: int, level: int) -> None:
        kids = [c for c in n.children if visible(c)]
        hidden = 0
        for idx, c in enumerate(kids):
            if budget[0] <= 0:
                hidden = len(kids) - idx
                break
            if keep(c):
                budget[0] -= 1
                out.append("  " * level + c.line(with_ref=with_ref))
                if depth + 1 < max_depth:
                    emit(c, depth + 1, level + 1)
                elif any(visible(x) for x in c.children):
                    out.append("  " * (level + 1) + f"… {sum(1 for _ in c.descendants())} descendants (depth limit; snapshot root={c.ref or 'this'} to expand)")
            else:
                emit(c, depth + 1, level)  # hoist children of skipped wrapper
        if hidden:
            out.append("  " * level + f"… {hidden} more children of {n.ref or n.role} not shown (node budget; snapshot root={n.ref} or use find)")

    if keep(root) or root.parent is None:
        out.append(root.line(with_ref=with_ref))
        budget[0] -= 1
        emit(root, 0, 1)
    else:
        emit(root, 0, 0)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Stable selectors
# ---------------------------------------------------------------------------
def _compound(n: Node, use_name: bool = True) -> str:
    from .selector import has_wildcard  # local import to avoid cycle
    s = n.role
    if n.aid and is_simple(n.aid) and not n.aid.isdigit():
        s += "#" + n.aid
    elif n.aid and not n.aid.isdigit():
        s += f"[id={quote(n.aid)}]"
    if n.cls in TEXT_AREAS:
        return s + f"[class={quote(n.cls)}]"
    if not use_name:
        return s
    if n.name and n.role == "window" and has_wildcard(n.name):
        s += f"[name={quote(n.name)}]"              # quoted alone, its star would be a wildcard
    elif n.name:
        s += " " + quote(n.name)
    elif n.label:
        s += f"[label={quote(n.label)}]"
    return s


def stable_selector(n: Node, scope: Node, index=None) -> str:
    """Shortest selector (in our grammar) that uniquely finds `n` under `scope`.

    Preference: role#id > role "name" > ancestor-anchored chain > :nth().
    Values that change at runtime (value text, refs, coordinates) are never used.
    `index`: a `selector.Index` of `scope`, for a caller that asks for many selectors of one tree (each one
    tries several candidates, and without it every try walks the whole tree).
    """
    from .selector import select as _select  # local import to avoid cycle

    def select(scope, sel):
        return _select(scope, sel, index=index)

    def unique(sel: str) -> bool:
        try:
            res = select(scope, sel)
        except Exception:
            return False
        return len(res) == 1 and res[0] is n

    cands = []
    if n.aid and not n.aid.isdigit():
        cands.append(_compound(n, use_name=False))
    cands.append(_compound(n))
    for c in cands:
        if unique(c):
            return c

    own = _compound(n)
    # anchor on the nearest ancestor that is itself uniquely identifiable
    for anc in n.ancestors():
        if anc is scope or anc.parent is None:
            break
        if not anc.is_interesting():
            continue
        a_sel = None
        for ac in ([_compound(anc, False)] if anc.aid and not anc.aid.isdigit() else []) + [_compound(anc)]:
            if unique_in(scope, ac, anc, index):
                a_sel = ac
                break
        if a_sel is None:
            continue
        chain = f"{a_sel} >> {own}"
        if unique(chain):
            return chain
        matches = select(scope, chain)
        if n in matches:
            return f"{chain}:nth({matches.index(n)})"
        break
    matches = select(scope, own)
    if n in matches:
        return f"{own}:nth({matches.index(n)})" if len(matches) > 1 else own
    return own


def unique_in(scope: Node, sel: str, target: Node, index=None) -> bool:
    from .selector import select
    try:
        r = select(scope, sel, index=index)
    except Exception:
        return False
    return len(r) == 1 and r[0] is target


def changes_nothing(action: str, node: Node, value=None) -> bool:
    """The control was already as `action` wants it (or the action only shows it), so the app owes no visible reaction."""
    if action in ("set_value", "select") and (value or action == "set_value"):
        return str(node.value or "") == str("" if value is None else value)
    return action in ("focus", "scroll_into_view") or action == "select" and bool(node.selected) \
        or action == "expand" and node.expand == "expanded" or action == "collapse" and node.expand == "collapsed"
