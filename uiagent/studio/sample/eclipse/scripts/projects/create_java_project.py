# uiagent-script: {"title": "Create a Java project", "group": "Projects", "params": {"project": "DemoProject"}, "status": "verified", "description": "Composed from the verified Capability create_java_project."}
from uiagent.script import params, step
from uiagent.session import Session

P = params({"project": "DemoProject"})
W = 'window "New Java Project"'
s = Session()  # headless: no mouse, keyboard or focus

with step("attach to Eclipse"):
    s.attach(window="Eclipse IDE", process="eclipse.exe", timeout=10)
with step("open the New Java Project wizard"):
    s.act("menu", value="File > New > Java Project")
    assert s.wait_for(W, timeout=20)["ok"], "the wizard did not open"
with step("name the project"):
    s.act("set_value", W + ' >> edit[label="Project name"]', P["project"],
          expect=[{"target": W + ' >> button "Finish"', "state": "enabled"}])
    s.act("uncheck", W + ' >> checkbox "Create module-info.java file"')
with step("finish"):
    s.act("click", W + ' >> button "Finish"')
    assert s.wait_for(W, state="gone", timeout=60)["ok"], "the wizard did not close"
with step("verify in Package Explorer"):
    r = s.expect([{"target": 'tab "Package Explorer" >> treeitem "' + P["project"] + '"'}], timeout=15)
    assert r["ok"], r
