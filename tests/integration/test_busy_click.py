"""A click whose handler blocks the app (UIAGENT_BACKGROUND=1; ticket 12 of http-api, blocker 2): on the demo app, on the
hidden desktop, its "Flash" button blocks the UI thread for 15 s. A session's click comes back sent and busy (not failed,
well before the handler ends), a Script's click step passes with `busy` and its `wait` step waits the app out, and the
app counts exactly one press per click: nothing was sent again."""
import json
import os
import sys
import time

from uiagent import background as B

from .conftest import DEMO, ROOT
from .test_background import DESKTOP, pytestmark  # noqa: F401

HERE = os.path.dirname(__file__)
BLOCK = 15


def test_a_click_that_blocks_the_app_is_sent_once_and_reported_busy(tmp_path):
    out = tmp_path / "said.json"
    proc = B.detach(["run-py", os.path.join(HERE, "busy_click.py"), str(DEMO), str(out), str(BLOCK)], DESKTOP,
                    log=tmp_path / "log.txt", cwd=str(ROOT))
    end = time.monotonic() + 240
    while proc.poll() is None and time.monotonic() < end:
        time.sleep(0.5)
    assert out.exists(), (tmp_path / "log.txt").read_text(errors="replace")
    said = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps(said, indent=1), file=sys.stderr)
    act = said["act"]
    assert "result" in act, act
    assert act["result"]["ok"] is True and act["result"]["busy"] is True, act
    assert act["seconds"] < BLOCK - 3, act                       # it came back while the app was still busy
    assert said["waited"] >= BLOCK - 3                              # and the app was really busy
    steps = [e for e in said["script"] if e["type"] == "step"]
    assert said["script"][-1]["ok"], steps
    assert steps[0]["busy"] is True and steps[1]["ok"] and "busy" not in steps[1], steps
    assert said["final"]["ok"], said["final"]          # still "Flashed 2" well after: one press per click, none again
