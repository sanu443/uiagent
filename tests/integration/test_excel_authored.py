r"""The agent-authored Excel Script (agent-authored-scripts ticket 07), rerun from a fresh start, then the oracle.

The Script was written, tested and handed over by a Studio Script chat's agent (the Claude provider); its published
revision and chat are kept in workspace/apps/excel/scripts/<id>/ (AUTHORED below). This test starts a new Excel
(`/x`, never a running one: the user's own may be open, so it refuses when any Excel runs), runs the published step
list on it through the native Backend with a file in a fresh temporary folder, then checks the result
independently: it reads the UIA tree (read-only: header cells, rows in the asked order, every row intact) and
checks that the saved file exists. Then Excel is closed through its window and the folder removed. No COM, no
physical input. Slow (about 2 minutes a run), so it runs only with UIAGENT_EXCEL_AUTHORED=1:

    $env:UIAGENT_EXCEL_AUTHORED=1; py -m pytest tests/integration/test_excel_authored.py -s

The oracle also runs on its own against a running Excel (by pid), e.g. after a Studio Test run:

    py tests/integration/test_excel_authored.py <pid> <saved .xlsx> [sort column] [Descending|Ascending]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "workspace" / "apps" / "excel" / "scripts"
AUTHORED = {"employee-table-create-sort-and-save": "Claude"}        # by provider
EXE = Path(os.environ.get("UIAGENT_EXCEL_EXE", r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"))
TABLE = {"Ana": ("Sales", 4200), "Bogdan": ("IT", 6100), "Carmen": ("HR", 3900), "Dan": ("IT", 7300),
         "Elena": ("Sales", 5000), "Florin": ("HR", 4600)}
COLUMNS = ["Name", "Department", "Salary"]
if str(ROOT) not in sys.path:              # run as a plain script (the oracle on its own)
    sys.path.insert(0, str(ROOT))

pytestmark = [pytest.mark.desktop,
              pytest.mark.skipif(os.environ.get("UIAGENT_EXCEL_AUTHORED") != "1",
                                 reason="set UIAGENT_EXCEL_AUTHORED=1")]


# ------------------------------------------------------------------------------ the oracle (read-only)

def cells(pid: int) -> dict:
    """{cell id: value} for A1:C8 as the UIA tree shows them, read by a fresh Backend (not the Script's)."""
    from uiagent.explore.backend import PywinautoBackend
    root = PywinautoBackend(pid).snapshot()
    want = {f"{c}{r}" for c in "ABC" for r in range(1, 9)}
    return {n.aid: n.value or "" for n in root.walk() if n.aid in want and n.cls == "XLSpreadsheetCell"}


def oracle(pid: int, saved: Path, column: str = "Salary", direction: str = "Descending") -> list:
    """What is wrong with the result, as plain sentences (empty = all there)."""
    got, wrong = cells(pid), []
    head = [got.get(f"{c}1") for c in "ABC"]
    if head != COLUMNS:
        wrong.append(f"header cells are {head}, not {COLUMNS}")
    rows = [(got.get(f"A{r}", ""), got.get(f"B{r}", ""), got.get(f"C{r}", "")) for r in range(2, 8)]
    for name, dept, sal in rows:
        if TABLE.get(name) != (dept, int(sal) if sal.isdigit() else sal):
            wrong.append(f"row {name!r}, {dept!r}, {sal!r} is not one of the 6 rows")
    if sorted(r[0] for r in rows) != sorted(TABLE):
        wrong.append(f"names are {[r[0] for r in rows]}, not the 6 rows")
    i = COLUMNS.index(column)
    keys = [int(r[i]) if r[i].isdigit() else r[i].lower() for r in rows]
    if keys != sorted(keys, reverse=direction.lower().startswith("desc")):
        wrong.append(f"rows are not sorted by {column} {direction.lower()}: {[r[i] for r in rows]}")
    if got.get("A8", ""):
        wrong.append(f"an extra row 8: {got.get('A8')!r}")
    if not saved.is_file():
        wrong.append(f"no saved file {saved}")
    return wrong


# ------------------------------------------------------------------------------ the run

def excel_pids() -> set:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return {int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"EXCEL.EXE"')}


def close_excel(pid: int) -> None:
    """Close the Excel this test started through its window (WM_CLOSE); answer "Don't Save"; kill it by pid last."""
    from uiagent.explore.backend import PywinautoBackend
    from uiagent.selector import select
    b = PywinautoBackend(pid)
    for w in b.snapshot().children:
        if w.name.endswith("Excel"):
            b.act(w, "close")
    end = time.time() + 20
    while pid in excel_pids() and time.time() < end:
        dont = select(b.snapshot(), 'button "Don\'t Save"') if pid in excel_pids() else []
        if dont:
            b.act(dont[0], "invoke")
        time.sleep(0.5)
    if pid in excel_pids():
        subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)


def published(sid: str) -> dict:
    d = SCRIPTS / sid
    rev = json.loads((d / "published.json").read_text(encoding="utf-8"))["revision"]
    return json.loads((d / "revisions" / f"{int(rev):04d}.json").read_text(encoding="utf-8"))["script"]


@pytest.mark.parametrize("sid", sorted(AUTHORED))
@pytest.mark.parametrize("run", [1, 2])
def test_the_published_script_from_a_fresh_start(sid, run):
    from uiagent import script as SC
    from uiagent.explore.backend import PywinautoBackend
    if excel_pids():
        pytest.skip("Excel is already running: close it first (the test never touches an Excel it didn't start)")
    if not EXE.exists():
        pytest.skip(f"Excel not found at {EXE} (set UIAGENT_EXCEL_EXE)")
    script = published(sid)
    params = SC.normalize(script)["params"]
    path_param = next(p["name"] for p in params if p.get("kind") in ("file", "path", "text")
                      and ("path" in p["name"].lower() or "file" in p["name"].lower()))
    folder = Path(tempfile.mkdtemp(prefix="uiagent-excel07-"))
    saved = folder / f"salaries-{run}.xlsx"
    values = {path_param: str(saved)}
    proc, pid = subprocess.Popen([str(EXE), "/x"]), None
    try:
        pid = proc.pid
        time.sleep(8)                                             # the start screen
        events = list(SC.run(script, values, PywinautoBackend(pid), timeout=20))
        for e in events:
            if e["type"] == "step":
                print(f"{'ok  ' if e['ok'] else 'FAIL'} {e['seconds']:6.2f}s {e['text']}"
                      + ("" if e["ok"] else f"\n     expected {e['expected']}\n     found {e['found']}"))
        failed = [e for e in events if e["type"] == "step" and not e["ok"]]
        assert not failed, [(e["text"], e["found"]) for e in failed]
        column = next((p.get("default") for p in params if set(p.get("options") or ()) == set(COLUMNS)), "Salary")
        direction = next((p.get("default") for p in params if "Ascending" in (p.get("options") or ())), "Descending")
        assert oracle(pid, saved, column, direction) == []
    finally:
        if pid is not None and pid in excel_pids():
            close_excel(pid)
        proc.wait(timeout=30)
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    pid_arg, file_arg = int(sys.argv[1]), Path(sys.argv[2])
    col = sys.argv[3] if len(sys.argv) > 3 else "Salary"
    way = sys.argv[4] if len(sys.argv) > 4 else "Descending"
    problems = oracle(pid_arg, file_arg, col, way)
    print(json.dumps(cells(pid_arg), sort_keys=True))
    print("\n".join(problems) if problems else "oracle: everything there")
    sys.exit(1 if problems else 0)
