"""Which Studio API routes the page calls and which the commands call, read from their source (test_parity.py).

A route is "METHOD /api/path" with `{}` for each value in the path and no query string.

The page (static/*.js): every `api.get|post|del|stream(...)`, `fetch(...)`, `new EventSource(...)` and `href="..."`.
Its path is a string, a template literal, a helper (`const scriptUrl = id => `...``) or a local `const url = ...`.
What can't be read raises `Unreadable`, so a new way to call the server never goes unnoticed.

The commands (uiagent/commands/*.py, uiagent/studio/author.py): every `<client>.get|post|delete|download|upload|
stream|follow("/api/...", ...)` with a literal template, as studio/client.py asks for."""
import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / "uiagent" / "studio" / "static"
COMMANDS = [ROOT / "uiagent" / "commands", ROOT / "uiagent" / "studio" / "author.py"]
CLIENT = {"get": "GET", "download": "GET", "follow": "GET", "post": "POST", "upload": "POST", "stream": "POST",
          "delete": "DELETE"}


class Unreadable(Exception):
    """The page calls the server in a way this module does not understand: teach it here."""


# ------------------------------------------------------------------------------------------------- the page

_CALL = re.compile(r"""\bapi\.(get|post|del|stream)\(|\b(fetch)\(|\bnew\s+(EventSource)\(|\b(href)=(?=["'`](?:/api/|\$\{\w+Url\())""")
_HELPER = re.compile(r"\bconst (\w+Url) = (?:\(([^)]*)\)|(\w+)) => ")
_PAGE_METHOD = {"get": "GET", "post": "POST", "del": "DELETE", "stream": "POST", "EventSource": "GET", "href": "GET"}


def _end(js: str, i: int, stop: str) -> int:
    """The index of the first character of `stop` at or after `i` that is outside strings and brackets."""
    while i < len(js):
        c = js[i]
        if c in stop:
            return i
        if c in "\"'`":
            i = _string_end(js, i)
        elif c in "([{":
            i = _end(js, i + 1, {"(": ")", "[": "]", "{": "}"}[c]) + 1
        else:
            i += 1
    raise Unreadable(f"no {stop!r} found")


def _string_end(js: str, i: int) -> int:
    quote, i = js[i], i + 1
    while js[i] != quote:
        if js[i] == "\\":
            i += 2
        elif quote == "`" and js.startswith("${", i):
            i = _end(js, i + 2, "}") + 1
        else:
            i += 1
    return i + 1


def _split(args: str) -> list:
    """Top-level comma-separated parts."""
    out, i = [], 0
    while i < len(args):
        try:
            j = _end(args, i, ",")
        except Unreadable:
            j = len(args)
        out.append(args[i:j].strip())
        i = j + 1
    return out


class _Page:
    def __init__(self, js: str):
        self.js = re.sub(r"(?m)(^|\s)//.*$", r"\1", js)
        self.helpers, self.used = {}, []                  # used: source ranges where a route was read
        for m in _HELPER.finditer(self.js):
            end = _end(self.js, m.end(), ";")
            params = [p.split("=")[0].strip() for p in _split(m[2] if m[2] is not None else m[3])]
            self.helpers[m[1]] = (params, self.js[m.end():end])
            self.used.append((m.end(), end))

    def paths(self, expr: str, at: int, names: dict) -> set:
        """The paths an expression can give, each value as {}; a local `url` is looked up in the source before `at`."""
        expr = expr.strip()
        if expr[:1] in "\"'`" and _string_end(expr, 0) == len(expr):
            return {self._template(expr, at, names)}
        call = re.match(r"(\w+Url)\(", expr)
        if call and call[1] in self.helpers and _end(expr, call.end(), ")") == len(expr) - 1:
            params, body = self.helpers[call[1]]
            return self.paths(body, at, dict(zip(params, _split(expr[call.end():-1]))))
        choice = re.match(r"[\w.]+ \? ", expr)                              # published ? `...` : scriptUrl(id)
        if choice:
            middle = _end(expr, choice.end(), ":")
            branches = [b for b in (expr[choice.end():middle], expr[middle + 1:]) if b.strip() != "null"]
            return set().union(*(self.paths(b, at, names) for b in branches))
        if re.fullmatch(r"\w+", expr):
            found = [m for m in re.finditer(rf"\bconst {expr} = ", self.js[:at])]
            if found:
                start = found[-1].end()
                end = _end(self.js, start, ";")
                self.used.append((start, end))
                return self.paths(self.js[start:end], start, names)
        raise Unreadable(f"can't read the route in {expr[:120]!r}")

    def _one(self, expr: str, at: int, names: dict) -> str:
        found = self.paths(expr, at, names)
        if len(found) != 1:
            raise Unreadable(f"several routes inside one path: {expr[:120]!r}")
        return found.pop()

    def _template(self, literal: str, at: int, names: dict) -> str:
        out, i, text = "", 0, literal[1:-1]
        while i < len(text):
            if literal[0] != "`" or not text.startswith("${", i):
                if text[i] == "?":
                    break                                                  # the query string
                out, i = out + text[i], i + 1
                continue
            end = _end(text, i + 2, "}")
            inner, i = text[i + 2:end], end + 1
            optional = re.fullmatch(r'(\w+) \? "/" \+ \1 : ""', inner)     # ${rest ? "/" + rest : ""}
            if optional:
                value = names.get(optional[1])
                out += "/" + self._one(value, at, {}) if value else ""
            elif re.match(r"\w+Url\(", inner) and not out:
                out += self._one(inner, at, names)
            elif out.endswith("/"):
                out += "{}"
            elif re.search(r'"\?', inner):                                 # ${deep ? "?deep=1" : ""}
                break
            else:
                raise Unreadable(f"can't read {inner[:80]!r} in {literal[:120]!r}")
        return out

    def routes(self) -> set:
        found = set()
        for m in _CALL.finditer(self.js):
            kind = next(g for g in m.groups() if g)
            if kind == "href":
                start, end = m.end(), _href_end(self.js, m.end())
                expr = "`" + self.js[start + 1:end] + "`"
                args = [expr]
            else:
                start, end = m.end(), _end(self.js, m.end(), ")")
                args = _split(self.js[start:end])
            if args[0] == "path" and kind == "fetch":
                continue                                                   # inside `api` itself
            paths = self.paths(args[0], m.start(), {})
            self.used.append((start, end))
            method = _PAGE_METHOD.get(kind) or (re.search(r'method: "(\w+)"', " ".join(args[1:])) or ["", "GET"])[1]
            found |= {f"{method} {_canonical(path)}" for path in paths}
        for m in re.finditer(r"/api/|\b\w+Url\(", self.js):
            if m[0] != "/api/" and m[0][:-1] not in self.helpers:
                continue
            if not any(a <= m.start() < b for a, b in self.used):
                line = self.js[self.js.rfind("\n", 0, m.start()) + 1:].split("\n")[0]
                raise Unreadable(f"a route outside a call this module knows: {line.strip()[:160]}")
        return found


def _href_end(js: str, i: int) -> int:
    """The end of an attribute inside a template literal: its quote, outside ${...}."""
    quote, i = js[i], i + 1
    while js[i] != quote:
        i = _end(js, i + 2, "}") + 1 if js.startswith("${", i) else i + 1
    return i


def _canonical(path: str) -> str:
    """A named provider is a value like any other."""
    return re.sub(r"^/api/providers/[^/]+", "/api/providers/{}", path)


def page_routes(js: str = None) -> set:
    if js is not None:
        return _Page(js).routes()
    # sw.js only tells API requests from files
    return set().union(*(_Page(f.read_text(encoding="utf-8")).routes() for f in sorted(PAGE.glob("*.js"))
                         if f.name != "sw.js"))


# ------------------------------------------------------------------------------------------------- the commands

def command_routes(sources: list = None) -> dict:
    """{route: the files that call it}."""
    out: dict = {}
    for f in [p for s in sources or COMMANDS for p in (sorted(s.glob("*.py")) if s.is_dir() else [s])]:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CLIENT \
                    and node.args and isinstance(node.args[0], ast.Constant) and \
                    str(node.args[0].value).startswith("/api/"):
                out.setdefault(f"{CLIENT[node.func.attr]} {_canonical(node.args[0].value)}", []).append(f.name)
    return out


def missing() -> dict:
    """{route: the file of parity_missing/ that lists it}."""
    out = {}
    for f in sorted((Path(__file__).parent / "parity_missing").glob("*.txt")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                out[line.strip()] = f.name
    return out
