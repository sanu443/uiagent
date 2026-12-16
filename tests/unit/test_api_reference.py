"""Every route is in the manual's API REFERENCE: every route the page calls (read from static/*.js) and every route the
engine serves (read from its dispatch: the path words and methods it compares with). `routes.py` reads all sides; the
reference's form is checked by test_manual.py.

There are no exceptions: a route the page needs is a route an agent may call."""
import pytest

from . import routes as R


def page_problems(page: set, documented: set) -> list:
    return [f"{r}: the page calls it, the manual's API REFERENCE does not have it" for r in sorted(page - documented)]


def test_every_route_of_the_page_is_in_the_manual():
    assert page_problems(R.page_routes(), R.documented()) == []


def test_every_route_the_engine_serves_is_in_the_manual():
    assert R.undocumented_served(R.documented(canonical=False)) == []


def test_every_documented_route_is_one_the_engine_serves():
    """The other way: a route in the manual whose words or method the dispatch never compares with is made up."""
    words = {w for _, ws, _ in R.served().values() for w in ws}
    methods = {m for _, _, ms in R.served().values() for m in ms}
    wrong = [r for r in R.documented(canonical=False)
             if r.split()[0] not in methods
             or not all(x in words or x in ("api", "{}") for x in r.split()[1].split("/") if x)]
    assert wrong == []


# ----------------------------------------------------------------------------------------- the checks must fail

MANUAL = """# x

## API REFERENCE

Intro.

### Things

What the things are for.

```
GET /api/things
    every thing, newest first
    api GET /api/things
POST /api/things/THING/run   {fast?}
    runs one thing: a long operation
    api POST /api/things/t1/run @{fast = $true}
GET /api/providers/copilot/status?deep=1
    a provider's sign-in
    api GET /api/providers/claude/status
DELETE /api/things/THING
    x
    api DELETE /api/other/t1
GET /api/things
    again
    api GET /api/things
not a route
```

### Empty

```
GET /api/empty
    has no purpose paragraph
    api GET /api/empty
```

## NEXT
"""


def test_the_reference_is_read_and_a_gap_in_its_form_is_found():
    assert R.documented(MANUAL) == {"GET /api/things", "POST /api/things/{}/run", "GET /api/providers/{}/status",
                                    "DELETE /api/things/{}", "GET /api/empty"}
    assert "GET /api/providers/copilot/status" in R.documented(MANUAL, canonical=False)
    assert sorted(R.reference_problems(MANUAL)) == sorted([
        "API REFERENCE: 'not a route' is no route (METHOD /api/...)",
        "DELETE /api/things/{}: what does it do?",
        "DELETE /api/things/{}: no example (`api DELETE /api/...`)",
        "GET /api/things: written 2 times",
        "section Empty: its first paragraph should say what its routes are for"])


def test_a_route_of_the_page_that_the_manual_lacks_is_found():
    [said] = page_problems(R.page_routes() | {"POST /api/brand-new"}, R.documented())
    assert said.startswith("POST /api/brand-new")


def test_a_route_the_engine_serves_that_the_manual_lacks_is_found():
    source = R.STUDIO.joinpath("engine.py").read_text(encoding="utf-8").replace(
        'if rest == ["stop"] and method == "POST":',
        'if rest == ["restart"] and method == "PUT":\n        return None\n    if rest == ["stop"] and method == "POST":')
    said = R.undocumented_served(R.documented(canonical=False), {"engine.py": source})
    assert said == ["engine.py route: the engine serves /api/engine/...restart..., the manual's API REFERENCE has no such route",
                    "engine.py route: the engine serves PUT /api/engine/..., the manual's API REFERENCE has no such route"]


def test_a_dispatch_function_that_moved_is_an_error_not_a_gap():
    with pytest.raises(R.Unreadable):
        R.served({"engine.py": "def elsewhere(h, method, rest):\n    pass\n"})


def test_a_new_route_in_the_page_is_found_however_it_is_called():
    page = """
      const thingUrl = (t, rest = "") => `/api/things/${enc(t.id)}${rest ? "/" + rest : ""}`;   // not /api/comment
      const r = await api.get("/api/a");  api.post(`/api/apps/${S.appId}/b`, { x: f(1, 2) });
      await api.del(`${thingUrl(f.thing)}/c/${cur.key}?x=${y}`);
      api.stream(thingUrl(t, "run"), {}, ev => {});  new EventSource(thingUrl(t));
      const url = cur ? `${thingUrl(f)}/sets/${cur.scope}` : null;
      await api.post(url, {});
      api.get(op ? `${thingUrl(t)}/published` : "/api/draft");
      fetch(`/api/import?${q}`, { method: "POST", body });  fetch("/api/plain");
      el.innerHTML = `<a href="/api/apps/${enc(S.appId)}/zip" download><a href="${thingUrl(t)}/export?all=1">`;
      api.post("/api/providers/claude/logout");  api.get(`/api/providers/${p}/status${deep ? "?deep=1" : ""}`);
    """
    assert R.page_routes(page) == {
        "GET /api/a", "POST /api/apps/{}/b", "DELETE /api/things/{}/c/{}", "POST /api/things/{}/run",
        "GET /api/things/{}", "POST /api/things/{}/sets/{}", "POST /api/import", "GET /api/plain",
        "GET /api/apps/{}/zip", "GET /api/things/{}/published", "GET /api/draft",
        "GET /api/things/{}/export", "POST /api/providers/{}/logout", "GET /api/providers/{}/status"}


@pytest.mark.parametrize("js", ['navigator.sendBeacon("/api/bye");', "api.post(somewhere, {});",
                                "api.get(`/api/x${y}`);",
                                "const aUrl = x => `/api/a/${x}`; link.href = `${aUrl(1)}/zip`;"])
def test_a_call_that_cannot_be_read_is_an_error_not_a_gap(js):
    with pytest.raises(R.Unreadable):
        R.page_routes(js)
