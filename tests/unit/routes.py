"""Which Studio API routes the page calls and which the commands call, read from their source (test_parity.py).

A route is "METHOD /api/path" with `{}` for each value in the path and no query string.

The page (static/*.js): every `api.get|post|del|stream|follow(...)`, `fetch(...)`, `new EventSource(...)` and `href="..."`.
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

_CALL = re.compile(r"""\bapi\.(get|post|del|stream|follow)\(|\b(fetch)\(|\bnew\s+(EventSource)\(|\b(href)=(?=["'`](?:/api/|\$\{\w+Url\())""")
_HELPER = re.compile(r"\bconst (\w+Url) = (?:\(([^)]*)\)|(\w+)) => ")
_PAGE_METHOD = {"get": "GET", "post": "POST", "del": "DELETE", "stream": "POST", "follow": "GET", "EventSource": "GET", "href": "GET"}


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


# ------------------------------------------------------------------------------------------------- the manual

MANUAL = ROOT / "AGENT_MANUAL.md"
REFERENCE = "\n## API REFERENCE\n"
METHODS = ("GET", "POST", "DELETE")
_ENTRY = re.compile(r"^(GET|POST|DELETE) (/api/\S*)(.*)$")


def documented_path(path: str, canonical: bool = True) -> str:
    """The manual's path as a route: no query string, a word in CAPITALS (APP, SCRIPT, ...) is a value: `{}`; a named
    provider too, unless `canonical` is false (the engine's dispatch compares with the name)."""
    path = "/".join("{}" if re.fullmatch(r"[A-Z][A-Z_]*", x) else x for x in path.split("?", 1)[0].split("/"))
    return _canonical(path) if canonical else path


def documented(manual: str = None, canonical: bool = True) -> set:
    """The routes of the API REFERENCE, "METHOD /api/path"."""
    written, _ = api_reference(manual)
    return {f"{m.group(1)} {documented_path(m.group(2), canonical)}"
            for entries in written.values() for head, *_ in entries if (m := _ENTRY.match(head))}


def api_reference(manual: str = None) -> tuple:
    """({route: (usage line, what it does, [example, ...], section)}, {section title: its text}) of the manual's
    API REFERENCE. In its code blocks a route is a line at the margin, `METHOD /api/path[?query] [body]`, and what
    belongs to it is indented: lines that say what it does, and examples that start with `api ` (the helper the
    reference defines first). A route written twice is reported by `reference_problems`."""
    manual = MANUAL.read_text(encoding="utf-8") if manual is None else manual
    body = re.split(r"^## ", manual.split(REFERENCE, 1)[1], flags=re.M)[0] if REFERENCE in manual else ""
    sections = {s.split("\n", 1)[0].strip(): s for s in re.split(r"^### ", body, flags=re.M)[1:]}
    out: dict = {}
    for title, text in sections.items():
        for block in re.findall(r"^```\n(.*?)^```", text, flags=re.M | re.S):
            for entry in re.split(r"\n(?=\S)", block.strip("\n")):
                head, *rest = entry.splitlines()
                m = _ENTRY.match(head)
                key = f"{m.group(1)} {documented_path(m.group(2))}" if m else head
                rest = [x.strip() for x in rest]
                out.setdefault(key, []).append((head, " ".join(x for x in rest if not x.startswith("api ")),
                                                [x for x in rest if x.startswith("api ")], title))
    return out, sections


def example_route(example: str):
    """`api POST /api/apps/notepad/scripts @{...}` -> ("POST", "/api/apps/notepad/scripts")."""
    words = example.split()
    if len(words) < 3 or words[1] not in METHODS:
        return None
    return words[1], words[2].strip("\"'").split("?", 1)[0]


def matches(route: str, method: str, path: str) -> bool:
    """Does an example's concrete path fit a route's template (`{}` takes any one segment, `$x` too)?"""
    want_method, template = route.split(" ", 1)
    t, p = template.split("/"), _canonical(path).split("/")
    return method == want_method and len(t) == len(p) and all(a == "{}" or a == b for a, b in zip(t, p))


def reference_problems(manual: str = None) -> list:
    """What is wrong with the API REFERENCE's form: a line at the margin that is no route, a route twice, one with
    no sentence on what it does or no example of itself, a section without its purpose first."""
    written, sections = api_reference(manual)
    out = []
    if not sections:
        return ["the manual has no API REFERENCE with ### sections"]
    for key, entries in sorted(written.items()):
        if not _ENTRY.match(entries[0][0]):
            out.append(f"API REFERENCE: {key!r} is no route (METHOD /api/...)")
            continue
        if len(entries) > 1:
            out.append(f"{key}: written {len(entries)} times")
        head, does, examples, _ = entries[0]
        if len(does) < 10:
            out.append(f"{key}: what does it do?")
        if not any((r := example_route(e)) and matches(key, *r) for e in examples):
            out.append(f"{key}: no example (`api {key.split()[0]} /api/...`)")
    for title, text in sections.items():
        first = text.split("\n", 1)[-1].strip().split("\n\n", 1)[0]
        if not first or first.startswith("```"):
            out.append(f"section {title}: its first paragraph should say what its routes are for")
    return out


# ------------------------------------------------------------------------------------------------- the engine

STUDIO = ROOT / "uiagent" / "studio"
# Where the engine decides which route a request is: each function and the path its comparisons are relative to.
DISPATCH = {
    ("server.py", "_api"): "/api",
    ("server.py", "_copilot"): "/api/providers/{}",
    ("server.py", "_project"): "/api/apps/{}/projects",
    ("server.py", "_step_script"): "/api/apps/{}/scripts/{}",
    ("engine.py", "route"): "/api/engine",
    ("operations.py", "route"): "/api/operations",
    ("runfiles.py", "route"): "/api/runs",
    ("relay.py", "route"): "/api/sessions",
    ("reads.py", "route"): "/api/read",
    ("backgroundapps.py", "route"): "/api/background",
    ("jobs.py", "route"): "/api/apps/{}",
    ("approvals.py", "route"): "/api/apps/{}",
    ("projectprofile.py", "route"): "/api/apps/{}/projects",
}
PATH_NAMES = {"p", "sub", "rest", "what", "prov"}      # the names a dispatch function gives the path's parts


def served(sources: dict = None) -> dict:
    """What the engine's dispatch compares the path and the method with, read from its source:
    {(file, function): (prefix, {path word}, {method})}. Only comparisons that involve a path name (`p`, `sub`,
    `rest`, `what`, `prov`) or `method` count, so `mode == "focused"` is no route."""
    out = {}
    for (file, func), prefix in DISPATCH.items():
        source = (sources or {}).get(file)
        if source is None:
            source = (STUDIO / file).read_text(encoding="utf-8")
        fn = next((n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef) and n.name == func), None)
        if fn is None:
            raise Unreadable(f"{file}: no function {func}: update DISPATCH in tests/unit/routes.py")
        words, methods = set(), set()
        for node in ast.walk(fn):
            if not isinstance(node, ast.Compare):
                continue
            names = {n.id for side in [node.left, *node.comparators] for n in ast.walk(side) if isinstance(n, ast.Name)}
            strings = {n.value for side in [node.left, *node.comparators] for n in ast.walk(side)
                       if isinstance(n, ast.Constant) and isinstance(n.value, str)}
            if "method" in names:
                methods |= strings
            elif names & PATH_NAMES:
                words |= strings
        out[(file, func)] = (prefix, words, methods)
    return out


def undocumented_served(routes: set, sources: dict = None) -> list:
    """Each path word and method the dispatch compares with that no documented route under its prefix has.
    `routes`: `documented(canonical=False)`, so that a named provider (`copilot`) counts as a word."""
    out = []
    for (file, func), (prefix, words, methods) in served(sources).items():
        pattern = re.compile(re.escape(prefix).replace(r"\{\}", r"[^/]+") + "(/|$)")
        under = [r.split(" ", 1) for r in routes if pattern.match(r.split(" ", 1)[1])]
        have = {x for _, path in under for x in path.split("/")[prefix.count("/") + 1:] if x}
        out += [f"{file} {func}: the engine serves {prefix}/...{w}..., the manual's API REFERENCE has no such route"
                for w in sorted(words - have)]
        out += [f"{file} {func}: the engine serves {m} {prefix}/..., the manual's API REFERENCE has no such route"
                for m in sorted(methods - {m for m, _ in under})]
    return out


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
