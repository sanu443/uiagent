"""Script export and import through the Studio HTTP API, with the fake app (scriptapp.py) behind the Backend.

Ticket 18: a Script exports to one zip (the published revision, a manifest with app, app version, scope, Parameters
and Capabilities used, the Author Parameter files, the generated Python; chats only when asked). It runs with that file
alone (`py -m uiagent run-script x.zip`). Importing it into a Studio that doesn't know the app asks for the app path,
and for the Project path when the Script is Project-specific; import never touches this PC's Operator sets; a Script
exported on another app version is "not verified on this version" until a run passes here.
"""
import io
import json
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from .scriptapp import make_app, projects
from .test_api_contract import question
from .test_studio import call, dirs  # noqa: F401 - fixture
from .test_studio_params import TWO
from .test_studio_scripts import events, results

ROOT = Path(__file__).resolve().parents[2]
APP = {"name": "Fake", "exe": r"C:\fake\fake.exe", "window": "Main", "process": "fake.exe"}


class Box:
    """One Studio server on the fake app, its files in `root` (a clean PC: its own LOCALAPPDATA and App Models)."""

    def __init__(self, root: Path, monkeypatch, version="1.0"):
        self.root, self.mp, self.version, self.handed = root, monkeypatch, version, []
        from uiagent.studio.server import Handler
        self.use()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.backend_factory = lambda app, script: self.handed.append(make_app()) or self.handed[-1]
        self.httpd.app_version = lambda app: self.version
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def use(self):
        """This PC's folders become the current ones (Studio reads them per request)."""
        self.mp.setenv("UIAGENT_STUDIO_DIR", str(self.root / "studio"))
        self.mp.setenv("UIAGENT_DOCS_ROOT", str(self.root / "docs"))
        self.mp.setenv("UIAGENT_MODEL_DIR", str(self.root / "models"))

    def __call__(self, method, path, body=None):
        self.use()
        return call(self.base, method, path, body)

    def raw(self, method, path, data=b""):
        """(status, headers, body bytes) for the zip routes."""
        self.use()
        req = urllib.request.Request(self.base + path, method=method, data=data if method == "POST" else None,
                                     headers={"X-Studio": "1", "Content-Type": "application/zip"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def import_zip(self, data: bytes, query=""):
        code, _, body = self.raw("POST", "/api/scripts/import" + query, data)
        return code, json.loads(body.decode())

    def close(self):
        self.httpd.shutdown()


@pytest.fixture
def pcs(tmp_path, monkeypatch):
    """The Author's PC and a clean Operator PC, both on app version 1.0."""
    author, operator = Box(tmp_path / "author", monkeypatch), Box(tmp_path / "operator", monkeypatch)
    yield author, operator
    author.close()
    operator.close()


def authored(pc, script=TWO, publish=True):
    """The Author's app and Script with an Author Parameter file "Library one" as the default; published."""
    a = pc("POST", "/api/apps", dict(APP, research=False, survey=False))[1]
    s = pc("POST", f"/api/apps/{a['id']}/scripts", {"script": script})[1]
    url = f"/api/apps/{a['id']}/scripts/{s['id']}"
    pc("POST", f"{url}/sets", {"scope": "author", "name": "Library one",
                               "values": {"name": "Lib1", "template": "Library"}, "default": True, "by": "author"})
    if publish:
        assert pc("POST", f"{url}/publish", {})[0] == 200
    return a, s, url


def quote(text):
    return urllib.request.quote(text, safe="")


def program(pc, name="fake.exe"):
    """The app's program on this PC (an empty file: the fake app is what runs)."""
    f = pc.root / "programs" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"")
    return str(f)


def export(pc, url, query=""):
    code, headers, data = pc.raw("GET", f"{url}/export{query}")
    assert code == 200, data
    assert headers["Content-Type"] == "application/zip"
    return data


def run(pc, url, body=None):
    code, stream = pc("POST", f"{url}/run", {"published": True, **(body or {})})
    assert code == 200, stream
    return events(stream)


def test_export_then_import_into_a_clean_studio_runs_with_the_same_result(pcs):
    author, operator = pcs
    a, s, url = authored(author)
    at_author = run(author, url)
    data = export(author, url)

    code, r = operator.import_zip(data)                    # the Operator's Studio doesn't know the app
    assert code == 409 and question(r, "needs_app")["needs_app"]["name"] == "Fake" and r["needs_app"]["process"] == "fake.exe"
    assert operator.import_zip(data, "?app_path=" + quote(r"D:\nowhere\fake.exe"))[0] == 400   # not a program
    exe = program(operator)
    code, r = operator.import_zip(data, "?app_path=" + quote(exe))
    assert code == 200, r
    app = operator("GET", "/api/state")[1]["apps"][0]
    assert (app["name"], app["exe"], app["process"], app["window"]) == ("Fake", exe, "fake.exe", "Main")
    url2 = f"/api/apps/{r['app']}/scripts/{r['script']}"
    assert operator("GET", "/api/apps/" + r["app"] + "/published")[1]["scripts"][0]["id"] == r["script"]
    at_operator = run(operator, url2)

    assert results(at_operator) == results(at_author) and at_operator[-1]["ok"] is True
    assert projects(operator.handed[-1]) == projects(author.handed[-1]) == ["Lib1"]   # the Author's default set
    assert operator("GET", url2)[1]["not_verified_on_version"] is None              # same version: nothing to check


def members(data: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n) for n in z.namelist()}


def test_chats_are_excluded_unless_requested(pcs):
    author, operator = pcs
    a, s, url = authored(author)
    chat = author("POST", f"/api/apps/{a['id']}/chats", {"script": s["id"], "title": "How I built it"})[1]
    assert author("GET", f"{url}/chats")[1]["chats"][0]["id"] == chat["id"]

    plain = members(export(author, url))
    assert not [n for n in plain if n.startswith("chats/")]
    assert json.loads(plain["manifest.json"])["chats"] is False

    data = export(author, url, "?chats=1")
    assert f"chats/{chat['id']}.json" in members(data)
    code, r = operator.import_zip(data, "?app_path=" + quote(program(operator)))
    assert code == 200 and r["chats"] == 1
    got = operator("GET", f"/api/apps/{r['app']}/scripts/{r['script']}/chats")[1]["chats"]
    assert [c["title"] for c in got] == ["How I built it"]


def test_manifest_names_app_version_scope_parameters_capabilities_and_the_published_revision(pcs):
    author, _ = pcs
    a, s, url = authored(author)
    model = Path(author.root / "models" / a["id"] / "capabilities")
    model.mkdir(parents=True)
    (model / "new_project.json").write_text(json.dumps({                  # its steps are part of the Script
        "name": "new_project", "title": "Open the New Project wizard", "status": "verified",
        "verified_on": {"app_version": "1.0"}, "steps": TWO["steps"][:2]}), encoding="utf-8")
    (model / "delete_all.json").write_text(json.dumps({
        "name": "delete_all", "status": "verified", "steps": [{"do": "menu", "value": "Edit > Delete..."}]}),
        encoding="utf-8")
    author("POST", url, {"script": dict(TWO, title=TWO["title"], steps=TWO["steps"][:-1])})   # a later draft

    files = members(export(author, url))
    m = json.loads(files["manifest.json"])
    assert (m["title"], m["revision"], m["published"], m["app_version"], m["scope"]) == \
        ("Create a project", 1, True, "1.0", "general")
    assert (m["app"]["name"], m["app"]["process"], m["app"]["exe_name"]) == ("Fake", "fake.exe", "fake.exe")
    assert [(p["name"], p["kind"]) for p in m["params"]] == [("name", "text"), ("template", "choice")]
    assert [c["name"] for c in m["capabilities"]] == ["new_project"]
    assert len(json.loads(files["script.json"])["steps"]) == 6                   # the published one, not the draft
    assert json.loads(files["sets/library-one.json"])["values"] == {"name": "Lib1", "template": "Library"}
    assert "from uiagent.script import main" in files["create-a-project.py"].decode()

    draft = json.loads(members(export(author, url, "?revision=draft"))["script.json"])
    assert len(draft["steps"]) == 5


def test_zip_runs_on_its_own_from_a_terminal(pcs, tmp_path):
    author, _ = pcs
    a, s, url = authored(author)
    in_studio = results(run(author, url))
    f = tmp_path / "share" / "create-a-project.uiagent-script.zip"
    f.parent.mkdir()
    f.write_bytes(export(author, url))
    env = dict(os.environ, PYTHONPATH=str(ROOT), UIAGENT_SCRIPT_BACKEND="tests.unit.scriptapp:backend")
    p = subprocess.run([sys.executable, "-m", "uiagent", "run-script", str(f), "--json"], cwd=ROOT, env=env,
                       capture_output=True, text=True, timeout=60)
    evs = [json.loads(l) for l in p.stdout.splitlines() if l.startswith("{")]
    assert p.returncode == 0, p.stderr
    assert results(evs) == in_studio and evs[0]["values"] == {"name": "Lib1", "template": "Library"}
    p = subprocess.run([sys.executable, "-m", "uiagent", "run-script", str(f), "--json", "--param", "name=Other"],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert json.loads(p.stdout.splitlines()[0])["values"]["name"] == "Other" and p.returncode == 0


def test_another_app_version_is_not_verified_until_a_run_passes_here(pcs):
    author, operator = pcs
    operator.version = "2.0"
    a, s, url = authored(author)
    code, r = operator.import_zip(export(author, url), "?app_path=" + quote(program(operator)))
    assert r["not_verified_on_version"] == {"exported_on": "1.0", "this_pc": "2.0"}
    url2 = f"/api/apps/{r['app']}/scripts/{r['script']}"
    assert operator("GET", url2)[1]["not_verified_on_version"] == {"exported_on": "1.0", "this_pc": "2.0"}
    assert operator("GET", f"{url2}/published")[1]["not_verified_on_version"]["exported_on"] == "1.0"   # Run view
    assert operator("GET", f"/api/apps/{r['app']}/scripts")[1]["scripts"][0]["id"] == r["script"]
    run(operator, url2, {"values": {"name": "Gamma"}, "published": False})
    assert operator("GET", url2)[1]["not_verified_on_version"] is None


def test_reimport_updates_the_script_but_never_the_operator_sets(pcs):
    author, operator = pcs
    a, s, url = authored(author)
    code, r = operator.import_zip(export(author, url), "?app_path=" + quote(program(operator)))
    url2 = f"/api/apps/{r['app']}/scripts/{r['script']}"
    mine = operator("POST", f"{url2}/sets", {"scope": "operator", "name": "Mine", "values": {"name": "Op"},
                                             "default": True})[1]
    author("POST", url, {"script": dict(TWO, params=[dict(TWO["params"][0], default="New")] + TWO["params"][1:])})
    author("POST", f"{url}/publish", {})
    code, r2 = operator.import_zip(export(author, url))           # the app is known now: no question
    assert code == 200 and (r2["app"], r2["script"]) == (r["app"], r["script"]) and r2["revision"] == 2
    sets = {(x["scope"], x["name"]): x for x in operator("GET", f"{url2}/sets")[1]["sets"]}
    assert sets[("operator", "Mine")]["values"] == {"name": "Op"} and sets[("operator", "Mine")]["default"]
    assert ("author", "Library one") in sets
    assert operator("GET", url2)[1]["script"]["params"][0]["default"] == "New"


def test_a_project_script_asks_for_the_project_path_and_maps_to_a_project_here(pcs, tmp_path):
    author, operator = pcs
    there = tmp_path / "author-work" / "demo"
    there.mkdir(parents=True)
    a = author("POST", "/api/apps", APP)[1]
    proj = author("POST", f"/api/apps/{a['id']}/projects", {"path": str(there), "name": "Demo"})[1]
    script = dict(TWO, scope="project", project=proj["id"], params=TWO["params"] + [
        {"name": "where", "label": "Project", "kind": "folder", "project": True, "default": str(there)}])
    s = author("POST", f"/api/apps/{a['id']}/scripts", {"script": script})[1]
    url = f"/api/apps/{a['id']}/scripts/{s['id']}"
    author("POST", f"{url}/publish", {})
    data = export(author, url)
    m = json.loads(members(data)["manifest.json"])
    assert m["scope"] == "project" and m["project"] == {"id": "demo", "name": "Demo", "path": str(there)}

    exe = quote(program(operator))
    code, r = operator.import_zip(data, "?app_path=" + exe)
    assert code == 409 and question(r, "needs_project")["needs_project"]["name"] == "Demo"
    here = tmp_path / "operator-work" / "demo"
    here.mkdir(parents=True)
    code, r = operator.import_zip(data, f"?app_path={exe}&project_path={quote(str(here))}")
    assert code == 200, r
    [p] = operator("GET", f"/api/apps/{r['app']}/projects")[1]["projects"]
    assert (p["name"], p["path"], r["project"]) == ("Demo", str(here), p["id"])
    got = operator("GET", f"/api/apps/{r['app']}/scripts/{r['script']}")[1]["script"]
    assert got["project"] == p["id"] and got["params"][-1]["default"] == str(here)


def test_a_file_that_is_not_a_script_export_is_refused(pcs):
    _, operator = pcs
    assert operator.import_zip(b"not a zip")[0] == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "uiagent-script"}))
        z.writestr("../evil.json", "{}")
    code, r = operator.import_zip(buf.getvalue())
    assert code == 400 and "unsafe" in r["error"]
