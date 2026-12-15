"""Run one Script of this workspace from the terminal, the same way Studio's Run button does.

    py run.py windows-settings display/read_main_display.py          # a Python Script (path under scripts/)
    py run.py notepad type-a-line --param text=Hello                  # a step-list Script (folder id under scripts/)
    py run.py notepad type-a-line --json                              # step events as JSON lines

Exit code: 0 passed, 1 a step failed, 2 the app was not found.
"""
import json
import os
import subprocess
import sys

import uiwork as W
from uiagent import script as SC


def main(argv) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    app, name, rest = argv[0], argv[1], argv[2:]
    root = W.WORKSPACE / "apps" / app / "scripts"
    if (root / name / "script.json").is_file():                       # step list: uiagent's own runtime
        script = json.loads((root / name / "script.json").read_text(encoding="utf-8"))
        return SC.main(script, rest)
    path = root / name
    if path.suffix == ".py" and path.is_file():                       # Python Script: as Studio runs it
        env = dict(os.environ, PYTHONPATH=str(W.UIAGENT_REPO), PYTHONIOENCODING="utf-8")
        return subprocess.call([sys.executable, str(path), *rest], cwd=str(W.WORKSPACE / "apps" / app), env=env)
    print(f"no Script {name!r} in {root}")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
