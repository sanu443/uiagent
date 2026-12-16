"""`uiagent chat` as an agent's terminal runs it: a separate process with its own data folder, talking to a test engine
(Studio's server with the fake provider) through `--url`. Listing, creating, renaming, deleting and the errors, with
no LLM and no turn. Ticket 09 of exe-blackbox-tests moves these into the black-box suite, against the built exe.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from .test_command_chat import app, studio  # noqa: F401 - fixtures
from .test_studio import dirs  # noqa: F401 - fixture

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def run(studio, tmp_path):
    data = tmp_path / "process-data"
    env = {**os.environ, "PYTHONPATH": str(ROOT), "UIAGENT_STUDIO_DIR": str(data / "studio"),
           "UIAGENT_MODEL_DIR": str(data / "models"), "UIAGENT_DOCS_ROOT": str(data / "docs"), "UIAGENT_LOG": "off"}

    def run(*args, stdin: bytes = b""):
        p = subprocess.run([sys.executable, "-m", "uiagent", "chat", *args, "--url", studio.base, "--json"],
                           cwd=ROOT, env=env, input=stdin, capture_output=True, timeout=60)
        return p.returncode, json.loads(p.stdout.decode("utf-8"))
    return run


def test_chats_are_created_listed_renamed_and_deleted_from_another_process(run, app):
    code, data = run("new", app, "--no-explore", "--provider", "claude", "--title", "First")
    assert code == 0
    cid = data["chat"]["id"]
    code, data = run("list")
    assert code == 0 and [(c["id"], c["app"], c["title"], c["answering"], c["ended"]) for c in data["chats"]] == \
        [(cid, app, "First", False, None)]
    code, data = run("change", app, cid, "--title", "Renamed — ăîșț")
    assert code == 0 and data["chat"]["title"] == "Renamed — ăîșț"
    assert run("list", app)[1]["chats"][0]["title"] == "Renamed — ăîșț"
    code, data = run("show", app, cid)
    assert code == 0 and data["chat"]["messages"] == [] and data["chat"]["answering"] is False
    assert run("delete", app, cid)[0] == 0
    assert run("list")[1]["chats"] == []


def test_the_errors_are_clear_and_exit_1(run, app):
    cid = run("new", app, "--no-explore", "--provider", "claude")[1]["chat"]["id"]
    for args in (("show", app, "0123456789ab"), ("wait", app, "0123456789ab"), ("approvals", app, "0123456789ab"),
                 ("say", app, "0123456789ab", "hi")):
        code, data = run(*args)
        assert code == 1 and "0123456789ab" in data["error"], args
    code, data = run("show", "no-such-app", cid)
    assert code == 1 and "no-such-app" in data["error"]
    code, data = run("approve", app, cid)
    assert code == 1 and "0 pending requests" in data["error"]
    code, data = run("approve", app, cid, "0123456789")
    assert code == 1 and "0123456789" in data["error"]
    code, data = run("say", app, cid)
    assert code == 1 and "--file" in data["error"]
    code, data = run("say", app, cid, "--file", "-")                    # an empty stdin is an empty message
    assert code == 1 and "empty message" in data["error"]
    code, data = run("list", "--script", "x")
    assert code == 1 and "APP" in data["error"]
    code, data = run("wait", app, cid)                                  # no message yet: nothing to wait for
    assert code == 0 and data["ended"] is None and data["answering"] is False
