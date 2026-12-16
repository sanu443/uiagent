"""Group "sessions": driving apps tool by tool and reading them through the engine's API, as AGENT_MANUAL.md promises
(API REFERENCE: "Sessions", "Reads and the tree", "Long operations"), on the demo app on the Box's hidden desktop: two
sessions on two windows at once, a call that hangs past its `timeout` (504) and the session killed in the middle of it
while the other one keeps answering; a registered app started in a session; reads that name the app, a read in a
session, and the tree watch as a long operation, cancelled. Statuses: 200 (a tool that failed is `ok: false`), 404 no
such session or tool, 504 a call past its time limit."""
import time

from .box import find, walk

SECRET = "demo-secret-4711"                 # what the demo app's password field holds


def until(check, seconds=30, step=0.2):
    end = time.monotonic() + seconds
    while True:
        got = check()
        if got or time.monotonic() > end:
            return got
        time.sleep(step)


def test_two_sessions_on_two_windows_and_one_killed_in_the_middle_of_a_call(box):
    api = box.api
    one, two = box.demo(), box.demo()
    assert one.pid != two.pid
    a = api.post("/api/sessions/a/attach", {"args": {"window": one.window, "explore": False}, "background": True})
    b = api.post("/api/sessions/b/attach", {"args": {"pid": two.pid, "explore": False}, "background": True})
    assert a["ok"] and b["ok"] and a["session"]["app_pid"] == one.pid and b["session"]["window"] == two.window.strip("^$")
    listed = {s["name"]: s for s in api.get("/api/sessions")["sessions"]}
    assert listed["a"]["running"] and listed["b"]["running"] and listed["a"]["app_pid"] == one.pid, listed
    assert api.get("/api/sessions/b")["app_pid"] == two.pid

    # each session has its own app and refs
    for name, app in (("a", one), ("b", two)):
        shot = api.post(f"/api/sessions/{name}/call/ui_snapshot", {"args": {"interactive_only": True}})
        assert shot["ok"] and app.window.strip("^$") in str(shot["result"]) and "#projectName" in str(shot["result"])
    typed = api.post("/api/sessions/a/call/ui_act", {"args": {"action": "set_value", "target": "edit#projectName",
                                                               "value": "Saturn"}})
    assert typed["ok"] and typed["result"]["ok"], typed
    read = api.post("/api/sessions/b/read/describe", {"args": {"selector": "edit#projectName"}})
    assert read["ok"] and read["result"]["value"] in ("", None), read                     # b's app was not touched
    assert api.post("/api/sessions/a/read/snapshot", {"args": {"interactive": True}})["result"]["snapshot"].count("Saturn")
    failed = api.post("/api/sessions/a/call/ui_find", {"args": {"selector": "button[name="}})
    assert failed["ok"] is False and failed["error"], failed                              # a tool that failed: 200
    api.post("/api/sessions/a/call/ui_no_such_tool", {"args": {}}, ok=404)
    api.post("/api/sessions/nobody/call/ui_snapshot", {"args": {}}, ok=404)

    # a call that waits longer than its request may: 504, and the session stays busy with it until killed
    hung = api.post("/api/sessions/b/call/ui_wait", {"args": {"target": 'button "never there"', "timeout": 120},
                                                     "timeout": 2}, ok=504)
    assert hung["timed_out"] is True and hung["session"] == "b", hung
    t = time.monotonic()
    assert api.post("/api/sessions/a/call/ui_find", {"args": {"selector": "button#add"}})["ok"]
    assert time.monotonic() - t < 15                                                       # a is not held up by b
    killed = api.post("/api/sessions/b/kill")
    assert killed == {"killed": "b", "was_running": True}, killed
    gone = api.get("/api/sessions/b")
    assert gone["running"] is False and gone["ended"] == "killed", gone
    after = api.post("/api/sessions/b/call/ui_snapshot", {"args": {}})
    assert after["ok"] is False and after["ended"] == "killed", after
    assert two.pid in [x["pid"] for x in box.background()]                                 # killing never closes the app

    closed = api.delete("/api/sessions/a")
    assert closed == {"closed": "a", "app_open": True}, closed
    api.get("/api/sessions/a", ok=404)                                                     # closed: gone


def test_a_registered_app_is_started_in_a_session(box):
    """`start` with a registered app that already runs on the hidden desktop attaches to it."""
    api = box.api
    demo = box.demo()
    app = box.add_app("Demo", r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", process="powershell.exe",
                      window=demo.window)
    api.post(f"/api/apps/{app}/explore-first", {"answer": "no"})
    started = api.post("/api/sessions/s/start", {"args": {"app": app}, "background": True})
    assert started["ok"], started
    assert api.get("/api/sessions/s")["app_pid"] == demo.pid
    assert "#projectName" in str(api.post("/api/sessions/s/call/ui_snapshot", {"args": {}})["result"])
    api.delete("/api/sessions/s")


def test_reads_name_the_app_and_never_show_a_password(box):
    api = box.api
    demo = box.demo()
    at = {"window": demo.window, "background": True}
    tree = api.post("/api/read/tree", at)
    assert tree["ok"] and tree["session"]["name"].startswith("read-"), tree
    line = tree["result"]
    assert line["pid"] == demo.pid and line["elements"] == len(list(walk(line["windows"])))
    [password] = find(line, id="password")
    assert password["value"] is None and SECRET not in str(tree)
    found = api.post("/api/read/find", {**at, "args": {"selector": "button"}})
    assert found["ok"] and "button#add" in str(found["result"]) and found["session"]["name"] == tree["session"]["name"]
    listed = api.post("/api/read/windows", {"background": True, "args": {"filter": demo.window.strip("^$")}})
    assert listed["ok"] and demo.window.strip("^$") in str(listed["result"]), listed
    nothing = api.post("/api/read/snapshot", {"window": "^no window has this title 7f3a$", "background": True,
                                              "wait_window": 1})
    assert nothing["ok"] is False and nothing["error"], nothing
    api.post("/api/read/nonsense", at, ok=404)


def test_the_tree_watch_is_a_long_operation_that_sees_a_change_and_is_cancelled(box):
    api = box.api
    demo = box.demo()
    watch = api.post("/api/read/tree/watch", {"window": demo.window, "background": True, "seconds": 300,
                                              "wait": False})
    op = watch["id"]
    assert op in [o["id"] for o in api.get("/api/operations")["operations"]]
    assert until(lambda: api.get(f"/api/operations/{op}")["events"] >= 1), api.get(f"/api/operations/{op}")
    api.post("/api/sessions/w/attach", {"args": {"pid": demo.pid, "explore": False}, "background": True})
    api.post("/api/sessions/w/call/ui_act", {"args": {"action": "set_value", "target": "edit#projectName",
                                                       "value": "Jupiter"}})
    assert until(lambda: api.get(f"/api/operations/{op}")["events"] >= 2), api.get(f"/api/operations/{op}")
    assert api.post(f"/api/operations/{op}/cancel")["cancelled"] is True
    events = api.stream("GET", f"/api/operations/{op}/events", query={"after": 0})
    trees = [e for e in events if e["type"] == "tree"]
    assert find(trees[0], id="projectName")[0]["value"] in ("", None)
    assert any(find(t, id="projectName")[0]["value"] == "Jupiter" for t in trees[1:]), [t["elements"] for t in trees]
    assert events[-1]["type"] == "done" and events[-1]["reason"] == "cancelled", events[-1]
    ended = api.get(f"/api/operations/{op}")
    assert ended["state"] == "cancelled" and ended["kind"] == "watch", ended
    later = api.stream("GET", f"/api/operations/{op}/events", query={"after": len(events) - 1})
    assert [e["type"] for e in later] == ["done"]                                        # picked up from a point
    api.delete("/api/sessions/w")


def test_a_wait_that_does_not_hold_says_so(box):
    """The group's test that must fail: waiting for a control the app never shows is `ok: false`, not a pass."""
    api = box.api
    demo = box.demo()
    api.post("/api/sessions/n/attach", {"args": {"pid": demo.pid, "explore": False}, "background": True})
    said = api.post("/api/sessions/n/call/ui_wait", {"args": {"target": 'button "never there"', "timeout": 1}})
    assert said["ok"] is False or said["result"].get("ok") is False, said
    api.delete("/api/sessions/n")
