"""The user's draft "Create hello.txt" as it was written (UIAGENT_BACKGROUND=1; ticket 06 of wait-for-the-app) on a real
Notepad++ on the hidden desktop: its wildcard window names match, the text reaches the editor, and the file is saved under
the name the Script gives. Also a name that exists, an Open dialog, and typing into a window where nothing has the focus."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from uiagent import background as B

from .conftest import ROOT
from .test_background import DESKTOP, pytestmark  # noqa: F401

HERE = os.path.dirname(__file__)
NPP = Path(r"C:\Program Files\Notepad++\notepad++.exe")


@pytest.mark.skipif(not NPP.exists(), reason="Notepad++ is not installed")
def test_the_users_draft_saves_its_file_and_a_dialog_uses_the_name_it_is_given(tmp_path):
    out = tmp_path / "said.json"
    proc = B.detach(["run-py", os.path.join(HERE, "hello_draft.py"), str(NPP), str(tmp_path / "npp"), str(out)], DESKTOP,
                    log=tmp_path / "log.txt", cwd=str(ROOT))
    end = time.monotonic() + 300
    while proc.poll() is None and time.monotonic() < end:
        time.sleep(0.5)
    assert out.exists(), (tmp_path / "log.txt").read_text(errors="replace")
    said = json.loads(out.read_text(encoding="utf-8"))
    print(json.dumps(said, indent=1), file=sys.stderr)
    assert len(said) == 9, (tmp_path / "log.txt").read_text(errors="replace")
    for r in said[:5]:
        assert r["ok"] and r["files"] == {"Documents/hello.txt": "Hello world"}, r
    assert said[5]["ok"] and said[5]["files"] == {"Documents/hello.txt": "Hello world"}, said[5]
    assert said[6]["ok"] and said[7]["ok"], said[6:8]
    assert not said[8]["ok"] and "name the control" in said[8]["steps"][-1][2], said[8]
