r"""End-to-end against Microsoft Excel: the table-and-sort Script from a fresh start, then an independent oracle.

Opt-in (it starts Excel, types a workbook and saves a file): UIAGENT_EXCEL=1 python -m pytest tests/integration/test_excel.py
- UIAGENT_EXCEL_EXE: EXCEL.EXE (default: Microsoft 365's path)
- UIAGENT_EXCEL_SCRIPT: the step-list Script to run (default: the workspace's hand-verified
  workspace/apps/excel/scripts/table-and-sort/script.json; point it at a Studio Script's published revision to
  rerun an agent-authored one)
- UIAGENT_EXCEL_OUT: the folder the workbook is saved in (default: the Excel playground folder)

Each run: Excel is not running (the test refuses to touch an Excel it didn't start), the Script runs on a newly
started Excel with the native UIA Backend, and the oracle reads the UIA tree (header cells, the Salary column in
descending order, the names in matching order) and checks the saved file exists. Then Excel is closed through its
window (the workbook is saved, so no prompt; a "Don't Save" prompt is answered if it shows) and the file is deleted.
Nothing here uses Excel's COM API or physical input.
"""
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from .conftest import ROOT

pytestmark = [pytest.mark.desktop,
              pytest.mark.skipif(os.environ.get("UIAGENT_EXCEL") != "1", reason="set UIAGENT_EXCEL=1 to run")]

EXE = Path(os.environ.get("UIAGENT_EXCEL_EXE", r"C:\Program Files\Microsoft Office\root\Office16\EXCEL.EXE"))
SCRIPT = Path(os.environ.get("UIAGENT_EXCEL_SCRIPT",
                             ROOT / "workspace" / "apps" / "excel" / "scripts" / "table-and-sort" / "script.json"))
OUT = Path(os.environ.get("UIAGENT_EXCEL_OUT", Path(os.environ.get("LOCALAPPDATA", "")) / "uiagent" / "sandbox"
                          / "excel-playground"))
TABLE = {"Ana": ("Sales", 4200), "Bogdan": ("IT", 6100), "Carmen": ("HR", 3900), "Dan": ("IT", 7300),
         "Elena": ("Sales", 5000), "Florin": ("HR", 4600)}


def excel_pids() -> set:
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return {int(line.split('","')[1]) for line in out.splitlines() if line.startswith('"EXCEL.EXE"')}


def oracle(pid: int) -> dict:
    """What the UIA tree shows: {cell id: value} for A1:C8, read by a fresh Backend (not the Script's)."""
    from uiagent.explore.backend import PywinautoBackend
    root = PywinautoBackend(pid).snapshot()
    want = {f"{c}{r}" for c in "ABC" for r in range(1, 9)}
    return {n.aid: n.value or "" for n in root.walk() if n.aid in want and n.cls == "XLSpreadsheetCell"}


def close_excel(pid: int) -> None:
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


@pytest.mark.parametrize("run", [1, 2])
def test_table_and_sort_from_a_fresh_start(run):
    from uiagent import script as SC
    from uiagent.explore.backend import PywinautoBackend
    if excel_pids():
        pytest.skip("Excel is already running: close it first (the test never touches an Excel it didn't start)")
    if not EXE.exists():
        pytest.skip(f"Excel not found at {EXE} (set UIAGENT_EXCEL_EXE)")
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"uiagent-test-salaries-{run}.xlsx"
    path.unlink(missing_ok=True)
    script = json.loads(SCRIPT.read_text(encoding="utf-8"))
    path_param = next(p["name"] for p in SC.normalize(script)["params"]
                      if "path" in p["name"].lower() or "file" in p["name"].lower())
    proc, pid = subprocess.Popen([str(EXE)]), None
    try:
        end = time.time() + 60
        while not excel_pids() and time.time() < end:
            time.sleep(0.5)
        [pid] = excel_pids()
        time.sleep(8)                                             # the start screen
        events = list(SC.run(script, {path_param: str(path)}, PywinautoBackend(pid), timeout=20))
        for e in events:
            if e["type"] == "step":
                print(f"{'ok  ' if e['ok'] else 'FAIL'} {e['seconds']:6.2f}s {e['text']}"
                      + ("" if e["ok"] else f"\n     expected {e['expected']}\n     found {e['found']}"))
        failed = [e for e in events if e["type"] == "step" and not e["ok"]]
        assert not failed, [(e["text"], e["found"]) for e in failed]
        cells = oracle(pid)
        assert [cells.get(f"{c}1") for c in "ABC"] == ["Name", "Department", "Salary"], cells
        salaries = [int(cells[f"C{r}"]) for r in range(2, 8)]
        assert salaries == sorted((s for _, s in TABLE.values()), reverse=True), cells
        for r in range(2, 8):
            assert TABLE[cells[f"A{r}"]] == (cells[f"B{r}"], int(cells[f"C{r}"])), cells
        assert cells.get("A8", "") == ""
        assert path.is_file()
    finally:
        if pid is not None:
            close_excel(pid)
        else:
            proc.kill()
        proc.wait(timeout=30)
        path.unlink(missing_ok=True)
