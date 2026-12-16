"""Group "coverage": every route in AGENT_MANUAL.md's API REFERENCE has a black-box test. The routes are read from the
manual the Box ships (a line `METHOD /api/path` at the margin of a code block in that section; a word in CAPITALS is a
value), the tests from the group files' source: a route counts as tested when a test file calls it through the suite's
client (`api.get(path)`, `.post`, `.delete`, `.call("METHOD", path)`, `.stream("METHOD", path)`, or a helper of api.py
named in `HELPERS`). A path may be a string, an f-string, or built from a local name that holds one
(`base = f"/api/apps/{app}/scripts/{sid}"`, then `f"{base}/code"`). The few routes no test calls are in `NEVER`, each with
its reason. Needs no Box: it reads files only."""
import ast
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANUAL = HERE.parents[1] / "AGENT_MANUAL.md"
CLIENT = {"get": "GET", "post": "POST", "delete": "DELETE"}
# The helpers of api.py that call routes for a test: a Script run is started, then followed by its operation's id.
_FOLLOW = ["GET /api/operations/{}/events", "GET /api/operations/{}"]
HELPERS = {"run_script": ["POST /api/apps/{}/scripts/{}/run", *_FOLLOW],
           "run_python": ["POST /api/apps/{}/script/run", *_FOLLOW],
           "run_file": ["POST /api/runs", *_FOLLOW]}

# Routes no black-box test calls, and why. Keep this short: a new route gets a test, not an entry here.
NEVER = {
    "POST /api/pick": "opens Windows' file dialog on the user's desktop and waits for a person",
    "POST /api/apps/{}/reveal": "opens an Explorer window on the user's desktop",
    "POST /api/providers/{}/login": "opens the CLI's own sign-in on the user's desktop; the suite never signs anyone in",
    "POST /api/providers/{}/token": "signs Copilot in with a token; the suite never signs anyone in",
    "POST /api/providers/{}/logout": "signs the user's CLI out on this PC, also for other programs; the suite never signs anyone out",
    "POST /api/providers/{}/install": "downloads Copilot CLI from GitHub (the command `provider install copilot --from ZIP`, "
                                      "which installs without the engine, is tested by tests/integration/test_exe_copilot.py)",
}


class Unreadable(Exception):
    """A test calls a route in a way this file can't read: teach it here."""


def documented(manual: str) -> set:
    """The routes of the manual's API REFERENCE: "METHOD /api/path" with `{}` for each value, no query string."""
    body = manual.split("\n## API REFERENCE\n", 1)[1].split("\n## ", 1)[0] if "\n## API REFERENCE\n" in manual else ""
    out = set()
    for block in re.findall(r"^```\n(.*?)^```", body, flags=re.M | re.S):
        for m in re.finditer(r"^(GET|POST|DELETE) (/api/\S*)", block, flags=re.M):
            out.add(f"{m.group(1)} {canonical(re.sub(r'(?<=/)[A-Z][A-Z_]*(?=/|$)', '{}', m.group(2)))}")
    return out


def canonical(path: str) -> str:
    """No query string; a segment with a value in it is `{}`; a named provider is a value too."""
    path = "/".join("{}" if "{}" in x else x for x in path.split("?", 1)[0].split("/"))
    return re.sub(r"^/api/providers/[^/]+", "/api/providers/{}", path)


def _text(node, names: dict):
    """A string or f-string as a path; a value in it is `{}`, a local name holding a path is that path. None: no string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name) and node.id in names:
        return names[node.id]
    if isinstance(node, ast.JoinedStr):
        out = ""
        for part in node.values:
            if isinstance(part, ast.Constant):
                out += str(part.value)
            elif isinstance(part.value, ast.Name) and part.value.id in names:
                out += names[part.value.id]
            else:
                out += "{}"
        return out
    return None


def _scopes(tree):
    """The module, then each function at its top (or in a class): a function nested in one shares its names."""
    yield tree
    for n in tree.body:
        for f in (n.body if isinstance(n, ast.ClassDef) else [n]):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield f


def routes_called(source: str) -> set:
    """The routes a test file calls through the suite's client."""
    tree = ast.parse(source)
    module = {}
    found = set()
    for scope in _scopes(tree):
        names = dict(module)
        body = scope.body if scope is tree else list(ast.walk(scope))
        for node in body:
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1):
                continue
            target, value = node.targets[0], node.value
            pairs = zip(target.elts, value.elts) if isinstance(target, ast.Tuple) and isinstance(value, ast.Tuple) \
                and len(target.elts) == len(value.elts) else [(target, value)]
            for t, v in pairs:
                text = _text(v, names) if isinstance(t, ast.Name) else None
                if text is not None and text.startswith("/api/"):
                    names[t.id] = text
        if scope is tree:
            module = names
            continue
        for node in ast.walk(scope):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            attr, args = node.func.attr, node.args
            if attr in HELPERS:
                found |= set(HELPERS[attr])
                continue
            if attr in CLIENT and args:
                method, path = CLIENT[attr], _text(args[0], names)
            elif attr in ("call", "stream") and len(args) >= 2 and isinstance(args[0], ast.Constant):
                method, path = str(args[0].value), _text(args[1], names)
            else:
                continue
            if path is None or not (path.startswith("/api/") or path.startswith("{}/")):
                continue
            if path.startswith("{}"):
                raise Unreadable(f"line {node.lineno}: a path that starts with a value: {ast.unparse(args[0])}")
            found.add(f"{method} {canonical(path)}")
    return found


def fits(route: str, call: str) -> bool:
    """Does a call (`DELETE /api/x/sets/author/small`) fit a documented route (`DELETE /api/x/sets/{}/{}`)?"""
    (m1, t), (m2, c) = route.split(" ", 1), call.split(" ", 1)
    t, c = t.split("/"), c.split("/")
    return m1 == m2 and len(t) == len(c) and all(a == b or a == "{}" for a, b in zip(t, c))


def untested(routes: set, sources: dict, never: dict = NEVER) -> list:
    called = set().union(*map(routes_called, sources.values())) if sources else set()
    return sorted(r for r in routes - set(never) if not any(fits(r, c) for c in called))


def test_every_documented_route_has_a_black_box_test():
    routes = documented(MANUAL.read_text(encoding="utf-8"))
    assert len(routes) > 80 and "POST /api/sessions/{}/call/{}" in routes
    assert set(NEVER) <= routes, f"NEVER names routes the manual doesn't have: {set(NEVER) - routes}"
    sources = {p.name: p.read_text(encoding="utf-8") for p in HERE.glob("test_*.py")}
    assert untested(routes, sources) == []


def test_a_route_without_a_test_is_found():
    """The group's test that must fail: a documented route no test calls is reported; a test that calls it clears it."""
    manual = ("# x\n\n## API REFERENCE\n\n### Things\n\nFor things.\n\n```\nGET /api/things\n    all\n    api GET /api/things\n"
              "POST /api/things/THING/run   {fast?}\n    one\nDELETE /api/things/THING\n    gone\n"
              "GET /api/providers/copilot/status?deep=1\n    sign-in\nPOST /api/apps/APP/scripts/SCRIPT/run\n    run\n"
              "GET /api/operations/ID\n    one\n```\n\n## NEXT\n\n```\nGET /api/not-in-the-reference\n```\n")
    routes = documented(manual)
    assert routes == {"GET /api/things", "POST /api/things/{}/run", "DELETE /api/things/{}",
                      "GET /api/providers/{}/status", "POST /api/apps/{}/scripts/{}/run", "GET /api/operations/{}"}
    tests = {"test_x.py": (
        "def test_a(box):\n"
        "    api = box.api\n"
        "    x, base = 1, f'/api/things/{thing}'\n"
        "    api.get('/api/things', query={'x': 1})\n"
        "    api.stream('POST', f'{base}/run', {})\n"
        "    api.get(f'/api/providers/{p}/status')\n"
        "    api.call(method, '/api/things/x', ok=404)\n"
        "    api.post('/api/things/fast/run')\n")}
    assert untested(routes, tests, never={}) == ["DELETE /api/things/{}", "GET /api/operations/{}",
                                                 "POST /api/apps/{}/scripts/{}/run"]
    tests["test_y.py"] = "def test_b(box):\n    box.api.run_script('a', 's')\n"
    assert untested(routes, tests, never={"DELETE /api/things/{}": "why"}) == []


def test_a_path_that_cannot_be_read_is_an_error_not_a_gap():
    try:
        routes_called("def test_c(box):\n    box.api.get(f'{somewhere}/x')\n")
    except Unreadable:
        return
    raise AssertionError("a path built from an unknown name was not reported")
