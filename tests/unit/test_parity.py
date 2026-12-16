"""Everything the Studio page does has a command: the routes the page calls against those the commands call.

A route of the page without a command fails, but for `EXCEPTIONS`."""
import pytest

from . import routes as R

# The page's own business: native dialogs and an Explorer window. Commands take and print paths.
# Installing Copilot CLI: `provider install copilot` runs the same code (copilotcli.install) in the command's own process,
# so the download needs no engine and shows its progress in the terminal (docs/copilot-cli.md).
EXCEPTIONS = {"POST /api/pick", "POST /api/apps/{}/reveal", "POST /api/providers/{}/install"}


def problems(page, commands) -> list:
    return [f"{r}: the page calls it, no command does. Add one in uiagent/commands/"
            for r in sorted(page - set(commands) - EXCEPTIONS)]


def test_every_route_of_the_page_has_a_command():
    assert problems(R.page_routes(), R.command_routes()) == []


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


def test_a_route_without_a_command_fails():
    page, commands = R.page_routes() | {"POST /api/brand-new"}, R.command_routes()
    [said] = problems(page, commands)
    assert said.startswith("POST /api/brand-new")
