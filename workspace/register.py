"""Register every app of this workspace in uiagent Studio, so its Scripts are listed and run from the GUI.

    py register.py            # all apps/<id>/app.json
    py register.py my-app     # one

For each app Studio gets name, exe, process and window from app.json, and the App Model folder apps/<id> (Studio
lists apps/<id>/scripts/: step lists `<id>/script.json` and Python `<group>/<name>.py`). Documentation is not
set here: Studio keeps every app's docs in its one docs folder (Settings), which on this PC is documentation/.
Re-running updates the entry and keeps its creation date. Nothing else in Studio is touched.
"""
import json
import sys

import uiwork as W  # puts the uiagent code on sys.path
from uiagent.studio import store


def register(app_dir) -> dict:
    a = json.loads((app_dir / "app.json").read_text(encoding="utf-8"))
    old = next((x for x in store.apps() if x["id"] == a["id"]), {})
    return store.save_app({"id": a["id"], "name": a["name"], "exe": a.get("exe", ""),
                           "process": a.get("process", ""), "window": a.get("window", ""),
                           "model_dir": str(app_dir), "created": old.get("created")})


def main(argv) -> int:
    dirs = [W.WORKSPACE / "apps" / x for x in argv] or sorted(p.parent for p in (W.WORKSPACE / "apps").glob("*/app.json"))
    for d in dirs:
        rec = register(d)
        print(f"registered {rec['id']}: {rec['name']} -> {rec['model_dir']} (docs: {rec['docs_dir']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
