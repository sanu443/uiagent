# uiagent-script: {"title": "Read main display settings", "group": "Display", "status": "draft", "params": {"fields": "Display resolution, Display orientation, Scale", "close_after": "no", "json": "no"}, "description": "Opens Settings > System > Display and prints the current value of each setting in `fields` for the main display."}
"""Open Windows Settings on System > Display and print the current values of the main display.

    py apps/windows-settings/scripts/display/read_main_display.py
    py ... --param fields="Display resolution, Scale" --param json=yes

Parameters (defaults in the header line; Studio edits them in the Parameter file next to this script):
- fields: comma-separated setting names as Settings labels them (name or label of the control).
- close_after: yes = close Settings when done.
- json: yes = also print one line `{"Display resolution": "...", ...}`.

Output: one line `<field>: <value>` per field. Exit 0 = all read, 1 = a step failed.
With several monitors the Display page opens on the main display; the script checks that
"Make this my main display" is not offered as an unticked option, and fails if it is.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))   # the workspace folder (uiwork.py)
import uiwork as W  # noqa: E402

P = W.params({"fields": "Display resolution, Display orientation, Scale", "close_after": "no", "json": "no"})
fields = [f.strip() for f in str(P["fields"]).split(",") if f.strip()]
values = {}

with W.step("Open Settings > System > Display"):
    hwnd = W.open_app("windows-settings", target="ms-settings:display")

with W.step("Read the Settings window"):
    win = W.Window(hwnd, min_nodes=20)

with win:
    with W.step("Wait for the Display page"):
        win.one(contains=fields[0] if fields else "Display", timeout=15)

    with W.step("Check that the main display is selected"):
        main = win.find(contains="Make this my main display")
        if main and main[0].toggle == "off" and main[0].enabled:
            raise RuntimeError("Settings shows a display that is not the main one")

    for f in fields:
        with W.step(f"Read {f}"):
            n = win.one(contains=f, timeout=5)
            values[f] = win.read(n)

    if str(P["close_after"]).lower() in ("yes", "true", "1"):
        with W.step("Close Settings"):
            win.act(win.tree(), "close")

for f, v in values.items():
    print(f"{f}: {v}")
if str(P["json"]).lower() in ("yes", "true", "1"):
    print(json.dumps(values, ensure_ascii=False))
