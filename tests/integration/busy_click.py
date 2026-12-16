"""Run by test_busy_click.py on the hidden desktop (`uiagent run-py`): the demo app's "Flash" button blocks its UI thread
for some seconds in its click handler. A session's click, then a Script's click and wait, each press counted by the app.
Prints one JSON object: {act: {seconds, result | error}, waited, script: [events], final: the status check}."""
import json
import subprocess
import sys
import time

from uiagent import script as SC
from uiagent.session import Session

demo, out, block = sys.argv[1], sys.argv[2], sys.argv[3]
title = "uiagent busy"
app = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", demo, "-Title", title,
                        "-BusyClick", block])
said = {}
STATUS = f'window "{title}" >> text[aid="status"]'
try:
    s = Session(learn=False)
    s.attach(pid=app.pid, timeout=30)
    t = time.perf_counter()
    try:
        said["act"] = {"result": s.act("click", f'window "{title}" >> button "Flash"')}
    except Exception as e:  # noqa: BLE001 - what it raised is the result
        said["act"] = {"error": f"{type(e).__name__}: {e}"}
    said["act"]["seconds"] = round(time.perf_counter() - t, 2)
    end = time.monotonic() + 60                               # wait for the app, as the manual says: read again
    while time.monotonic() < end:
        try:
            if s.expect([{"target": STATUS, "name": "Flashed 1"}], timeout=1)["ok"]:
                break
        except Exception:  # noqa: BLE001 - not answering yet
            time.sleep(0.5)
    said["waited"] = round(time.perf_counter() - t, 2)
    script = {"title": "flash", "app": {"window": f"^{title}$"},
              "steps": [{"do": "click", "target": f'window "{title}" >> button "Flash"'},
                        {"do": "wait", "target": STATUS, "name": "Flashed 2", "timeout": 120}]}
    said["script"] = list(SC.run(script, {}, SC.backend_for(script)))
    time.sleep(int(block) + 3)                                  # a press sent twice would show "Flashed 3" by now
    said["final"] = s.expect([{"target": STATUS, "name": "Flashed 2"}], timeout=5)
finally:
    subprocess.run(["taskkill", "/pid", str(app.pid), "/t", "/f"], capture_output=True)
with open(out, "w", encoding="utf-8") as f:
    json.dump(said, f, default=str)
