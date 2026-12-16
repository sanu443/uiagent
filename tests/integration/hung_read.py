"""Run by test_hung_app.py on the hidden desktop (`uiagent run-py`): the demo app blocks its UI thread after a few seconds;
each read (uiagent/reads.py, what a session's read operation runs) is timed before and while it hangs.
Prints one JSON object: {timeouts, before: {what: [seconds, error]}, hung: {...}}."""
import json
import subprocess
import sys
import time

from uiagent import _uia, reads
from uiagent.session import Session

demo, out = sys.argv[1], sys.argv[2]
app = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", demo, "-Title",
                        "uiagent hung", "-HangAfter", "6"])
said = {"timeouts": _uia.timeouts(), "before": {}, "hung": {}}


def timed(where):
    for what, args in (("tree", {}), ("snapshot", {}), ("find", {"selector": "button"}), ("describe", {"selector": "edit#projectName"})):
        t = time.perf_counter()
        try:
            reads.read(s, what, args)
            error = None
        except Exception as e:  # noqa: BLE001 - what it raised is the result
            error = f"{type(e).__name__}: {e}"
        said[where][what] = [round(time.perf_counter() - t, 2), error]


try:
    s = Session(learn=False)
    s.attach(pid=app.pid, timeout=30)
    started = time.monotonic()
    timed("before")
    time.sleep(max(0.0, 8 - (time.monotonic() - started)))     # it hangs from 6 s on
    timed("hung")
finally:
    subprocess.run(["taskkill", "/pid", str(app.pid), "/t", "/f"], capture_output=True)
with open(out, "w", encoding="utf-8") as f:
    json.dump(said, f)
