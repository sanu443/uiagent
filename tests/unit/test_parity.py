"""Everything the Studio page does has a command: the routes the page calls against those the commands call.

A route without a command must be listed in `parity_missing/` (one file per ticket that will add it). That list only
shrinks: a listed route that has a command by now, or that the page no longer calls, fails too."""
import pytest

from . import routes as R

# The page's own business: native dialogs and an Explorer window. Commands take and print paths.
EXCEPTIONS = {"POST /api/pick", "POST /api/apps/{}/reveal"}


def problems(page, commands, missing) -> list:
    out = [f"{r}: the page calls it, no command does. Add one in uiagent/commands/" for r in
           sorted(page - set(commands) - set(missing) - EXCEPTIONS)]
    out += [f"{r}: has a command ({', '.join(commands[r])}). Delete its line in parity_missing/{missing[r]}"
            for r in sorted(set(missing) & set(commands))]
    out += [f"{r}: the page does not call it. Delete its line in parity_missing/{missing[r]}"
            for r in sorted(set(missing) - page)]
    return out


def test_every_route_of_the_page_has_a_command_or_is_listed_as_missing():
    assert problems(R.page_routes(), R.command_routes(), R.missing()) == []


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


def test_a_route_with_neither_a_command_nor_an_entry_fails():
    page, commands = R.page_routes() | {"POST /api/brand-new"}, R.command_routes()
    [said] = problems(page, commands, R.missing())
    assert said.startswith("POST /api/brand-new")


def test_the_missing_list_only_shrinks():
    page = {"GET /api/a", "GET /api/b"}
    said = problems(page, {"GET /api/a": ["x.py"]}, {"GET /api/a": "05.txt", "GET /api/b": "05.txt", "GET /api/gone": "06.txt"})
    assert len(said) == 2 and "x.py" in said[0] and "GET /api/gone" in said[1]
