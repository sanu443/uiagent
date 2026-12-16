"""Group "authoring": making Scripts through the engine's API, as AGENT_MANUAL.md promises (API REFERENCE; the routes of the
commands `script`, `params`, `python`; SCRIPTS; THE WHOLE FLOW): a step-list Script saved, revised, compared, rolled back,
Test run on Notepad++ (judged by the Witness) and published; a failed run repaired in a chat, which can't be published
before a run passes; typed Parameters and Parameter files of both scopes; Python Scripts saved, run and failing. A chat's
agent is a fake `claude` (`Box.fake_claude`): no LLM is called. Script runs go through `box.api.run_script` /
`run_python`, and a Script file through `run_file` (`POST /api/runs`). Statuses: 200 done, 400 refused, 404 no such thing, 409 a question."""
import json

from .box import ROOT
from .checks import npp_new_tab_with_text

SCRIPTS = ROOT / "tests" / "blackbox" / "scripts" / "notepad-plus-plus"


def script(name: str, **change) -> dict:
    """A Script of tests/blackbox/scripts/notepad-plus-plus/, with `change` applied."""
    return {**json.loads((SCRIPTS / name / "script.json").read_text(encoding="utf-8")), **change}


def block(name: str) -> str:
    """An agent's answer that holds a Script draft (the ```uiagent-script block that Studio takes the draft from)."""
    return f"Here is the Script.\n\n```uiagent-script\n{json.dumps(script(name), indent=1)}\n```\n"


def test_a_script_is_saved_revised_compared_rolled_back_test_run_and_published(box):
    api = box.api
    app = box.register_notepad_pp()
    saved = api.post(f"/api/apps/{app}/scripts", {"script": script("new-tab")})
    sid, base = saved["id"], f"/api/apps/{app}/scripts/{saved['id']}"
    assert saved["revision"] == 1 and saved["values"] == {"text": "Hello"}
    assert "Open a new tab" in saved["steps_text"]
    listed = api.get(f"/api/apps/{app}/scripts")["scripts"]
    assert [(s["id"], s["kind"], s["published"]) for s in listed] == [(sid, "steps", None)], listed
    assert "main(" in api.get(f"{base}/code")["code"]
    assert api.get(f"{base}/chats")["chats"] == []                       # written here, not in a chat

    second = api.post(base, {"script": script("new-tab", title="Type a text in a new tab, edited")})
    assert (second["id"], second["revision"]) == (sid, 2)
    assert [r["revision"] for r in api.get(f"{base}/revisions")["revisions"]] == [2, 1]
    assert api.get(f"{base}/revisions/1")["script"]["title"] == "Type a text in a new tab"
    diff = api.get(f"{base}/compare", query={"a": 1, "b": 2})["diff"]
    assert {"op": "-", "text": "Title: Type a text in a new tab"} in diff
    assert {"op": "+", "text": "Title: Type a text in a new tab, edited"} in diff
    back = api.post(f"{base}/rollback", {"revision": 1})
    assert back["revision"] == 3 and back["script"]["title"] == "Type a text in a new tab" and not back["published"]
    api.post(f"{base}/rollback", {"revision": 9}, ok=404)

    with box.witness(process="notepad++.exe", wait=120) as w:
        ran = api.run_script(app, sid, test=True, new_instance=True, values={"text": "From a Test run"})
        assert ran.done["ok"] and [e["ok"] for e in ran.of("step")] == [True] * 5, ran.events   # 4 steps + the postcondition
        npp_new_tab_with_text(w, "From a Test run")
    run = api.get(f"{base}/runs/{ran.done['run']}")
    assert run["ok"] and run["values"] == {"text": "From a Test run"} and run["revision"] == 3, run
    assert api.post(f"{base}/publish", {})["published"] == 3
    assert api.get(f"{base}/published")["revision"] == 3
    assert [s["id"] for s in api.get(f"/api/apps/{app}/published")["scripts"]] == [sid]
    box.api.post("/api/background/close", {"force": True})

    api.delete(base)
    assert sid in api.get(base, ok=404)["error"]


def test_a_failed_run_is_repaired_in_a_chat_and_published_only_after_a_run_passes(box):
    """The group's test that must fail: the Test run of a Script with a false check fails at that step, and its repair
    can't be published (400) until a run of it passes."""
    fake = box.fake_claude(block("new-tab"))
    api = box.api
    app = box.register_notepad_pp()
    (box.dir / "npp-model" / "index.md").write_text("# Notepad++\n", encoding="utf-8")   # repair needs an App Model
    sid = api.post(f"/api/apps/{app}/scripts", {"script": script("wrong-value")})["id"]
    base = f"/api/apps/{app}/scripts/{sid}"
    failed = api.run_script(app, sid, test=True, new_instance=True)
    assert failed.done["ok"] is False and failed.done["failed_step"] == 3, failed.events
    [bad] = [e for e in failed.of("step") if not e["ok"]]
    assert bad["index"] == 3 and bad.get("expected") and "found" in bad, bad
    assert failed.events[-1]["type"] == "repair" and failed.events[-1]["chat"]       # after done: put into a Script chat
    box.api.post("/api/background/close", {"force": True})

    chat = api.post(f"{base}/runs/{failed.done['run']}/repair", {"provider": "claude"})
    assert "never typed" in json.dumps(chat["pending"]), chat            # the failure waits to be sent
    events = api.stream("POST", f"/api/apps/{app}/chat", {"chat_id": chat["id"], "message": ""})
    [made] = [e for e in events if e["type"] == "script"]
    assert made["revision"] == 2 and made["id"] == sid, made
    assert "never typed" in (fake / "inbox.txt").read_text(encoding="utf-8")
    assert api.get(base)["needs_passing_run"]
    refused = api.post(f"{base}/publish", {}, ok=400)
    assert "passing run" in refused["error"], refused
    assert api.run_script(app, sid, test=True, new_instance=True).done["ok"]
    assert api.post(f"{base}/publish", {})["published"] == 2
    box.api.post("/api/background/close", {"force": True})


PARAMS = {
    "title": "Typed Parameters", "group": "Black-box tests", "description": "Only previewed: never run.",
    "app": {"window": " - Notepad\\+\\+", "process": "notepad++.exe"},
    "params": [{"name": "text", "label": "Text", "kind": "text", "default": "Hello", "required": True},
               {"name": "mode", "label": "Mode", "kind": "choice", "options": ["Normal", "Extended"], "default": "Normal"},
               {"name": "wrap", "label": "Wrap", "kind": "checkbox", "default": False},
               {"name": "parts", "label": "Parts", "kind": "checklist", "options": ["Alpha", "Beta", "Gamma"],
                "default": ["Alpha"]},
               {"name": "where", "label": "Folder", "kind": "folder", "required": False}],
    "steps": [{"do": "menu", "value": "Search > Find...", "say": "Open Find"},
              {"do": "set_value", "target": "edit", "value": "${text}", "say": "Look for ${text}"},
              {"do": "select", "target": "radiobutton \"${mode}\"", "say": "Mode ${mode}"},
              {"do": "check", "target": "checkbox \"Wrap around\"", "value": "${wrap}", "say": "Wrap ${wrap}"},
              {"do": "check", "target": "checkbox \"${parts}\"", "each": "parts", "say": "Tick ${parts}"}],
    "postcondition": []}


def test_typed_parameters_and_the_parameter_files_of_author_and_operator(box):
    """Previewed only (`.../preview`: nothing runs), so the app is a program that does not exist."""
    api = box.api
    app = box.add_app("Typed", box.dir / "bb-nothing.exe")
    sid = api.post(f"/api/apps/{app}/scripts", {"script": PARAMS})["id"]
    base = f"/api/apps/{app}/scripts/{sid}"

    def preview(**body) -> dict:
        return api.post(f"{base}/preview", body)

    def said(p) -> str:
        return "\n".join(s["text"] for s in p["steps"])
    shown = preview(values={"text": "Hi", "mode": "Extended", "wrap": True, "parts": ["Alpha", "Gamma"],
                            "where": str(box.dir)})
    assert shown["ok"] and shown["errors"] == {}, shown
    for line in ("Look for Hi", "Mode Extended", "Tick Alpha", "Tick Gamma"):
        assert line in said(shown), said(shown)
    assert "Tick Beta" not in said(shown)
    for name, wrong, word in (("mode", "Loud", "Loud"), ("wrap", "maybe", "wrap"), ("parts", ["Delta"], "Delta"),
                              ("where", str(box.dir / "not-there"), "not-there"), ("text", "", "")):
        p = preview(values={name: wrong})
        assert not p["ok"] and name in p["errors"] and word.lower() in p["errors"][name].lower(), (name, p["errors"])
    form = api.get(f"{base}/form")
    assert [(x["name"], x["kind"]) for x in form["params"]] == [(x["name"], x["kind"]) for x in PARAMS["params"]]
    live = api.post(f"{base}/form", {})                       # reads the running app's lists: none runs, the same form
    assert [x["name"] for x in live["params"]] == [x["name"] for x in form["params"]] and live["values"] == form["values"]

    small = api.post(f"{base}/sets", {"scope": "author", "name": "Small", "values": {"text": "From the Author",
                                                                                      "mode": "Extended"}})
    assert (small["scope"], small["id"]) == ("author", "small")
    api.post(f"{base}/sets", {"scope": "operator", "name": "Mine", "values": {"text": "From this PC"}, "default": True})
    files = {f"{x['scope']}/{x['id']}": x for x in api.get(f"{base}/sets")["sets"]}
    assert set(files) == {"author/small", "operator/mine"} and files["operator/mine"]["default"]
    assert files["author/small"]["values"] == {"text": "From the Author", "mode": "Extended"}
    assert "Look for From this PC" in said(preview())                                       # the default file
    assert "Look for From the Author" in said(preview(set="author/small"))
    assert "Look for Typed" in said(preview(set="author/small", values={"text": "Typed"}))
    assert api.get(f"{base}/form", query={"set": "author/small"})["values"]["mode"] == "Extended"

    changed = api.post(f"{base}/sets/author/small", {"name": "Tiny", "values": {"text": "From the Author", "wrap": True}})
    assert changed["name"] == "Tiny" and changed["values"] == {"text": "From the Author", "wrap": True}
    # a choice is checked when the file is used (its options may be read from the app on the PC that runs it)
    api.post(f"{base}/sets", {"scope": "author", "name": "Loud", "values": {"mode": "Loud"}})
    assert "Loud" in preview(set="author/loud")["errors"]["mode"]
    api.post(f"{base}/sets", {"scope": "author", "name": ""}, ok=400)
    # a name the Script doesn't have, or a checkbox that is neither true nor false: refused when saved, nothing saved
    assert "txet" in api.post(f"{base}/sets", {"scope": "operator", "name": "Typo", "values": {"txet": "x"}}, ok=400)["error"]
    assert "wrap" in api.post(f"{base}/sets/author/small", {"values": {"wrap": "maybe"}}, ok=400)["error"].lower()
    assert {x["name"] for x in api.get(f"{base}/sets")["sets"]} == {"Tiny", "Mine", "Loud"}
    api.delete(f"{base}/sets/author/small")
    api.delete(f"{base}/sets/author/loud")
    api.delete(f"{base}/sets/author/loud", ok=404)
    assert [f"{x['scope']}/{x['id']}" for x in api.get(f"{base}/sets")["sets"]] == ["operator/mine"]
    api.post(f"{base}/values", {"values": {"text": "Saved as the default"}})   # the default file's values
    assert "Look for Saved as the default" in said(preview())
    api.post(f"{base}/values", {"values": {"nope": 1}}, ok=400)
    refused = api.run_script(app, sid, ok=400, values={"mode": "Loud"})          # a run with a wrong value: nothing runs
    assert "mode" in refused.body["errors"], refused.body
    assert api.get(f"{base}/runs")["runs"] == []


HELLO = """# uiagent-script: {"title": "Say hello", "group": "Tests", "params": {"who": "World"}}
from uiagent import script
p = script.params({"who": "World"})
with script.step("greet"):
    print("hello", p["who"])
with script.step("fail on Nobody"):
    assert p["who"] != "Nobody", "nobody is there"
"""


def test_python_scripts_are_saved_run_and_a_failing_one_says_why(box):
    api = box.api
    app = box.add_app("Py", box.dir / "bb-nothing.exe")
    saved = api.post(f"/api/apps/{app}/script", {"code": HELLO, "meta": {}})
    path = saved["path"]
    assert path == "tests/say_hello.py", saved
    [listed] = [x for x in api.get(f"/api/apps/{app}/scripts")["scripts"] if x["kind"] == "python"]
    assert (listed["path"], listed["title"]) == (path, "Say hello")
    assert 'print("hello", p["who"])' in api.get(f"/api/apps/{app}/script", query={"path": path})["code"]
    assert api.post(f"/api/apps/{app}/script/params", {"path": path, "values": {"who": "Ana"}})["param_values"] == {
        "who": "Ana"}

    ran = api.run_python(app, path)
    assert ran.done["code"] == 0 and [s["ok"] for s in ran.of("step")] == [True, True], ran.events
    assert any(e["text"] == "hello Ana" for e in ran.of("line")), ran.events                  # its Parameter file
    failed = api.run_python(app, path, {"who": "Nobody"})
    assert failed.done["code"] != 0 and [s["ok"] for s in failed.of("step")] == [True, False], failed.events
    assert any("nobody is there" in e["text"] for e in failed.of("line"))

    source = box.dir / "hello.py"                                     # the file itself, as `run-py` runs it
    source.write_text(HELLO, encoding="utf-8")
    direct = api.run_file("run-py", source, params={"who": "Bea"})
    assert direct.done["code"] == 0 and any(e["text"] == "hello Bea" for e in direct.of("line")), direct.events
    api.run_file("run-py", box.dir / "not-there.py", ok=404)
    api.delete(f"/api/apps/{app}/script", query={"path": path})
    assert [x for x in api.get(f"/api/apps/{app}/scripts")["scripts"] if x["kind"] == "python"] == []
