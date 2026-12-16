"""UI Automation's timeouts on an app that doesn't answer (UIAGENT_BACKGROUND=1; docs/limitations.md "A hung app"): the
demo app, on the hidden desktop, blocks its UI thread in a handler; every read then fails with the documented error in
bounded time instead of hanging or giving a shortened tree."""
import json
import os
import sys
import time

from uiagent import _uia
from uiagent import background as B

from .conftest import DEMO, ROOT
from .test_background import DESKTOP, pytestmark  # noqa: F401

HERE = os.path.dirname(__file__)


def test_a_read_of_a_hung_app_fails_with_the_documented_error_in_bounded_time(tmp_path):
    out = tmp_path / "said.json"
    proc = B.detach(["run-py", os.path.join(HERE, "hung_read.py"), str(DEMO), str(out)], DESKTOP,
                    log=tmp_path / "log.txt", cwd=str(ROOT))
    end = time.monotonic() + 180
    while proc.poll() is None and time.monotonic() < end:
        time.sleep(0.5)
    assert out.exists(), (tmp_path / "log.txt").read_text(errors="replace")
    said = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps(said, indent=1), file=sys.stderr)
    assert said["timeouts"] == _uia.TIMEOUTS
    assert all(error is None for _, error in said["before"].values()), said["before"]
    bound = said["timeouts"]["connection"] * 2 + said["timeouts"]["transaction"] + 3
    for what, (seconds, error) in said["hung"].items():
        assert error and error.startswith("NotAnswering") and "does not answer" in error, (what, error)
        assert seconds < bound, (what, seconds)
