"""Selector language for UIA trees.

Designed so that any snapshot line (minus its [ref]) is a valid selector:

    button "Finish"                      role + exact name
    edit#searchBox                       role + AutomationId
    [name*="java project"]               any role, name contains (case-insensitive)
    treeitem[name~="^src(/main)?$"]      regex search on name
    window "New Java Project" >> button "Finish"     descendant
    menubar > menuitem "File"            direct child
    checkbox[label="Use default location"]:nth(0)
    edit[label^="Project name"]:enabled

Attributes: name id class value role help label text accel title
`*` in the quoted name of a `window`, anywhere but as its first character only, stands for any text:
    window "*new* - Notepad++*"          (then a star in front does too)
    window "*new 1 - Notepad++"          only in front: itself, the mark many editors put on unsaved text
In every other name and in `[name="..."]` a star is itself (`listitem "All files (*.*)"`); there, use `*=` or `~=`.

Operators:  =  exact (label: with or without its colon)   *=  contains(ci)   ^=  prefix(ci)   $= suffix(ci)   ~=  regex(ci)   != not equal
Pseudos:    :nth(k) (0-based, negative from end)  :first  :last  :enabled  :disabled
            :visible  :focused  :checked  :unchecked  :expanded  :collapsed  :selected
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import List, Optional

from .model import Node

ROLE_ALIASES = {
    "btn": "button", "textbox": "edit", "input": "edit", "check": "checkbox",
    "radiobutton": "radio", "menu_item": "menuitem", "tree_item": "treeitem",
    "list_item": "listitem", "tab_item": "tabitem", "label": "text", "statictext": "text",
    "hyperlink": "link", "dialog": "window", "*": "",
}


WILD = "wild"           # the operator of a window's quoted name with a wildcard (never written in a selector)


class SelectorError(ValueError):
    pass


@dataclass
class Attr:
    key: str
    op: str
    value: str
    _rx: Optional[re.Pattern] = None

    def match(self, n: Node) -> bool:
        try:
            v = n.attr(self.key) or ""
        except KeyError:
            raise SelectorError(f"unknown attribute {self.key!r}")
        if self.op == "=":
            return v == self.value or (self.key == "name" and _norm(v) == _norm(self.value)) \
                or (self.key == "label" and _no_colon(v) == _no_colon(self.value) != "")
        if self.op == WILD:
            if self._rx is None:
                self._rx = re.compile(".*".join(map(re.escape, _norm(self.value).split("*"))), re.S)
            return bool(self._rx.fullmatch(_norm(v)))
        if self.op == "!=":
            return v != self.value
        lv, lt = v.lower(), self.value.lower()
        if self.op == "*=":
            return lt in lv or lt in _norm(v).lower()
        if self.op == "^=":
            return lv.startswith(lt) or _norm(v).lower().startswith(lt)
        if self.op == "$=":
            return lv.endswith(lt)
        if self.op == "~=":
            if self._rx is None:
                self._rx = re.compile(self.value, re.I)
            return bool(self._rx.search(v))
        raise SelectorError(f"bad operator {self.op}")


def _norm(s: str) -> str:
    """Normalise mnemonics/accelerators: '&File' -> 'File', 'Save\tCtrl+S' -> 'Save'."""
    s = s.replace("&&", "\0").replace("&", "").replace("\0", "&")
    return s.split("\t")[0].strip()


def _no_colon(s: str) -> str:
    return s.strip().rstrip(":").strip()


def has_wildcard(name: str) -> bool:
    """Whether `name`, quoted in a `window` step, holds a star that stands for any text."""
    return "*" in name[1:]


def title_matches(quoted: str, title: str) -> bool:
    """Whether `window "<quoted>"` can name a window titled `title`, in any case (looking up what is known of it)."""
    return Attr("name", WILD if has_wildcard(quoted) else "=", quoted.strip().lower()).match(
        Node(role="window", name=title.strip().lower()))


@dataclass
class Compound:
    role: str = ""
    attrs: List[Attr] = field(default_factory=list)
    pseudos: List[tuple] = field(default_factory=list)  # (name, arg)

    def match(self, n: Node) -> bool:
        if self.role and n.role != self.role:
            return False
        for a in self.attrs:
            if not a.match(n):
                return False
        for name, _ in self.pseudos:
            if name in ("nth", "first", "last"):
                continue
            if not _PSEUDO[name](n):
                return False
        return True

    def pick(self, nodes: list) -> list:
        for name, arg in self.pseudos:
            if name == "nth":
                try:
                    nodes = [nodes[arg]]
                except IndexError:
                    nodes = []
            elif name == "first":
                nodes = nodes[:1]
            elif name == "last":
                nodes = nodes[-1:]
        return nodes


_PSEUDO = {
    "enabled": lambda n: n.enabled,
    "disabled": lambda n: not n.enabled,
    "visible": lambda n: not n.offscreen,
    "offscreen": lambda n: n.offscreen,
    "focused": lambda n: n.focused,
    "checked": lambda n: n.toggle == "on",
    "unchecked": lambda n: n.toggle == "off",
    "expanded": lambda n: n.expand == "expanded",
    "collapsed": lambda n: n.expand == "collapsed",
    "selected": lambda n: bool(n.selected),
    "interactive": lambda n: n.is_interactive(),
}


@dataclass
class Selector:
    steps: List[tuple]  # [(combinator, Compound)], combinator in {">>", ">"}
    source: str = ""


# an AutomationId may hold ':' but a ':' that starts a pseudo (`#FileTabButton:nth(0)`) ends it
_PSEUDO_START = "|".join(sorted(set(_PSEUDO) | {"nth", "first", "last"}, key=len, reverse=True))
_TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<desc>>>)
  | (?P<child>>)
  | (?P<str>"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')
  | (?P<attr>\[)
  | (?P<states>\{[a-z]+(?:,\s*[a-z]+)*\})
  | (?P<hash>\#(?:[A-Za-z0-9_\-.]|:(?!(?:""" + _PSEUDO_START + r""")(?![A-Za-z0-9_\-.])))+)
  | (?P<pseudo>:[a-z]+(?:\(\s*-?\d+\s*\))?)
  | (?P<word>[A-Za-z_*][A-Za-z0-9_]*)
""", re.X)

_ATTR = re.compile(r"""\[\s*([a-z]+)\s*(=|\*=|\^=|\$=|~=|!=)\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[^\]\s]+)\s*\]""")


def _unquote(s: str) -> str:
    if s[:1] in "\"'" and s[-1:] == s[:1]:
        body = s[1:-1]
        return re.sub(r"\\(.)", r"\1", body)
    return s


@lru_cache(maxsize=512)
def parse(text: str) -> Selector:
    text = text.strip()
    if not text:
        raise SelectorError("empty selector")
    steps: list = []
    comb = ">>"
    cur: Optional[Compound] = None
    pos = 0
    while pos < len(text):
        if text[pos] == "[":
            m = _ATTR.match(text, pos)
            if not m:
                raise SelectorError(f"bad attribute at {pos}: {text[pos:pos+30]!r}")
            if cur is None:
                cur = Compound()
            key = m.group(1)
            if key in ("aid", "automationid"):
                key = "id"
            cur.attrs.append(Attr(key, m.group(2), _unquote(m.group(3))))
            pos = m.end()
            continue
        m = _TOKEN.match(text, pos)
        if not m:
            raise SelectorError(f"unexpected {text[pos:pos+20]!r} at {pos}")
        kind = m.lastgroup
        tok = m.group()
        pos = m.end()
        if kind == "ws":
            continue
        if kind == "states" and cur is not None:        # copied with a snapshot line: how it was, not what to look for
            continue
        if kind == "states":
            raise SelectorError(f"{tok} alone selects nothing; write the element before it")
        if kind in ("desc", "child"):
            if cur is None:
                raise SelectorError(f"combinator {tok!r} without left side")
            steps.append((comb, cur))
            cur = None
            comb = ">>" if kind == "desc" else ">"
            continue
        if cur is None:
            cur = Compound()
        if kind == "word":
            if cur.role or cur.attrs:
                raise SelectorError(f"unexpected word {tok!r}; use >> between elements")
            r = tok.lower()
            cur.role = ROLE_ALIASES.get(r, r)
        elif kind == "str":
            name = _unquote(tok)
            cur.attrs.append(Attr("name", WILD if cur.role == "window" and has_wildcard(name) else "=", name))
        elif kind == "hash":
            cur.attrs.append(Attr("id", "=", tok[1:]))
        elif kind == "pseudo":
            pm = re.match(r":([a-z]+)(?:\(\s*(-?\d+)\s*\))?", tok)
            name, arg = pm.group(1), pm.group(2)
            if name not in _PSEUDO and name not in ("nth", "first", "last"):
                raise SelectorError(f"unknown pseudo :{name}")
            if name == "nth" and arg is None:
                raise SelectorError(":nth needs an index, e.g. :nth(0)")
            cur.pseudos.append((name, int(arg) if arg is not None else None))
    if cur is None:
        raise SelectorError("selector ends with a combinator")
    steps.append((comb, cur))
    return Selector(steps, text)


class Index:
    """The nodes under `scope` by id, name and role, so many selects on one unchanged tree don't each walk it.
    Valid only while the tree is not modified."""

    def __init__(self, scope: Node):
        self.scope = scope
        self.nodes = list(scope.descendants())
        self.by_id, self.by_name, self.by_role = {}, {}, {}
        for n in self.nodes:
            self.by_role.setdefault(n.role, []).append(n)
            if n.aid:
                self.by_id.setdefault(n.aid, []).append(n)
            if n.name:
                self.by_name.setdefault(_norm(n.name), []).append(n)

    def pool(self, comp: Compound) -> list:
        """A superset of the nodes `comp` matches, in document order: the smallest list that has them all."""
        pools = [self.by_role.get(comp.role, [])] if comp.role else [self.nodes]
        for a in comp.attrs:
            if a.op == "=" and a.value:
                if a.key == "id":
                    pools.append(self.by_id.get(a.value, []))
                elif a.key == "name" and _norm(a.value):
                    pools.append(self.by_name.get(_norm(a.value), []))
        return min(pools, key=len)

    def select(self, sel: Selector) -> List[Node]:
        ctx = None                                  # None: the scope itself, every indexed node is inside it
        for _, comp in sel.steps:
            found = [n for n in self.pool(comp) if comp.match(n)
                     and (ctx is None or any(id(a) in ctx for a in n.ancestors()))]
            found = comp.pick(found)
            if not found:
                return []
            ctx = {id(n) for n in found}
        return found


def select(scope: Node, selector, include_scope: bool = False, index: Optional[Index] = None) -> List[Node]:
    """All nodes under `scope` matching `selector`, in document order. `index` (an `Index` of `scope`) only makes
    it faster."""
    sel = parse(selector) if isinstance(selector, str) else selector
    if index is not None and index.scope is scope and not include_scope and all(c == ">>" for c, _ in sel.steps):
        return index.select(sel)
    ctx = [scope]
    first = True
    for comb, comp in sel.steps:
        seen = set()
        found = []
        walked = set()                              # contexts whose whole subtree was searched in this step
        for c in ctx:
            if comb == ">>" and len(ctx) > 1:
                if any(id(a) in walked for a in c.ancestors()):
                    continue                        # nested in one of them: nothing new in there
                walked.add(id(c))
            if comb == ">":
                pool = c.children
            else:
                pool = c.walk() if (first and include_scope) else c.descendants()
            for n in pool:
                if id(n) in seen:
                    continue
                if comp.match(n):
                    seen.add(id(n))
                    found.append(n)
        found = comp.pick(found)
        ctx = found
        first = False
        if not ctx:
            break
    return ctx


_NAMING = ("name", "label", "title", "text")
_MEANT = re.compile(r"\w\*\w|^\*.*\w.*\*$", re.S)       # not "All files (*.*)", "*new 1", "Password*", "2 * 3"


def nearest(scope: Node, selector: str, limit: int = 3) -> List[str]:
    """For a selector that matches nothing: the controls of the role it asks for, most alike first, as selectors (never
    with a value). Looked for where its parent steps do match, so `window "A" >> button "B"` names buttons of A, or
    windows when there is no A. [] when there is none of that role, or the selector does match."""
    from .model import _compound
    sel, found = parse(selector), [scope]
    for i, (_, comp) in enumerate(sel.steps):
        inside, found = found, select(scope, Selector(sel.steps[:i + 1]))
        if not found:
            break
    else:
        return []
    want = [a.value.replace("*", "").lower() for a in comp.attrs if a.key in _NAMING + ("id", "class")]
    pool = {id(n): n for p in inside for n in p.descendants() if n.role == comp.role or not comp.role and n.name}

    def alike(n: Node) -> float:
        have = [x.lower() for x in (n.name, n.label, n.aid, n.cls) if x]
        return max((difflib.SequenceMatcher(None, w, h).ratio() for w in want for h in have), default=0)
    ranked = sorted(pool.values(), key=lambda n: (n.offscreen, -alike(n)))
    return list(dict.fromkeys(_compound(n) for n in ranked))[:limit]


def literal_star(selector: str, sure: bool = True) -> Optional[str]:
    """The exact name or label in `selector` with a star that reads like a wildcard and is none, else None. `sure`:
    only a star that can hardly be part of a real name (`"*Save*"`, not `"All files (*.*)"`); else any star."""
    return next((a.value for _, c in parse(selector).steps for a in c.attrs if a.op == "=" and a.key in _NAMING
                 and (_MEANT.search(a.value) if sure else "*" in a.value)), None)
