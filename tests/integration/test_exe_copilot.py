"""Black box: the built exe finds, installs and reports Copilot CLI from a clean data folder (exe-blackbox-tests ticket 15).

Needs `UIAGENT_EXE` (the built `uiagent.exe`); skipped without it. `UIAGENT_COPILOT_ZIP`: GitHub's real
`copilot-win32-x64.zip` of the pinned version, to also install it with `--from` (no download in this test). Nothing here
imports uiagent: the exe is a process with its own folders, an empty PATH (no Python, no `copilot`) and its own port.
Nothing signs in or out.
"""
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

EXE = os.environ.get("UIAGENT_EXE")
pytestmark = pytest.mark.skipif(not EXE, reason="set UIAGENT_EXE to the built uiagent.exe")


@pytest.fixture
def pc(tmp_path):
    """A copy of the exe, a clean data folder and an environment with nothing of this PC's Copilot or Python."""
    exe = tmp_path / "bin" / "uiagent.exe"
    exe.parent.mkdir()
    shutil.copy2(EXE, exe)
    system = os.environ.get("SystemRoot", r"C:\Windows")
    env = {k: os.environ[k] for k in ("SystemRoot", "SystemDrive", "TEMP", "TMP", "COMPUTERNAME", "USERNAME",
                                      "PATHEXT", "ComSpec", "windir") if k in os.environ}
    data = tmp_path / "data"
    env.update(PATH=os.pathsep.join([rf"{system}\System32", system]), LOCALAPPDATA=str(data / "lad"),
               USERPROFILE=str(data / "user"), UIAGENT_STUDIO_DIR=str(data / "studio"), UIAGENT_DOCS_ROOT=str(data / "docs"),
               UIAGENT_MODEL_DIR=str(data / "models"), UIAGENT_MAP_DIR=str(data / "maps"), UIAGENT_LOG=str(data / "logs"),
               UIAGENT_STUDIO_PORT="0")
    (data / "user").mkdir(parents=True)

    def run(*args, ok=0):
        p = subprocess.run([str(exe), *args], env=env, cwd=str(tmp_path), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600)
        assert p.returncode == ok, (args, p.returncode, p.stdout, p.stderr)
        return json.loads(p.stdout) if "--json" in args else p.stdout
    run.env, run.data, run.tmp = env, data, tmp_path
    yield run
    subprocess.run([str(exe), "engine", "stop", "--force"], env=env, capture_output=True, timeout=120)


def test_provider_status_from_a_clean_data_folder(pc):
    st = pc("provider", "status", "copilot", "--json")["providers"]["copilot"]
    assert st["installed"] is False and st["source"] is None and st["signed_in"] is False
    assert "provider install copilot" in st["detail"] and "--from" in st["detail"]
    said = pc("provider", "models", "copilot", "--json", ok=1)["error"]
    assert "provider install copilot" in said

    bad = pc.tmp / "copilot-win32-x64.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("copilot.exe", b"MZ not GitHub's")
    said = pc("provider", "install", "copilot", "--from", str(bad), "--json", ok=1)["error"]
    assert "SHA-256" in said and "Nothing was installed" in said
    assert not any((pc.data / "studio" / "copilot").glob("1.*"))

    fake = pc.tmp / "mine" / "copilot.cmd"
    fake.parent.mkdir()
    fake.write_text("@echo GitHub Copilot CLI 1.2.3.\n")
    pc.env["UIAGENT_COPILOT"] = str(fake)
    pc("engine", "stop", "--force")                       # the engine reads the variable when it starts
    st = pc("provider", "status", "copilot", "--json")["providers"]["copilot"]
    assert (st["installed"], st["source"], st["version"], st["path"]) == (True, "UIAGENT_COPILOT", "1.2.3", str(fake))
    assert st["copilot_home"] == str(pc.data / "studio" / "copilot" / "home")


@pytest.mark.skipif(not os.environ.get("UIAGENT_COPILOT_ZIP"), reason="set UIAGENT_COPILOT_ZIP to GitHub's zip")
def test_the_real_copilot_cli_from_a_zip_without_network_access_needed(pc):
    got = pc("provider", "install", "copilot", "--from", os.environ["UIAGENT_COPILOT_ZIP"], "--json")
    folder = Path(got["path"]).parent
    assert got["source"] == "uiagent" and folder.parent == pc.data / "studio" / "copilot"
    assert (folder / "LICENSE.md").is_file() and got["first_start_s"] > 0
    st = pc("provider", "status", "copilot", "--json")["providers"]["copilot"]
    assert st["source"] == "uiagent" and st["version"] == got["version"] and st["signed_in"] is False
    assert not (pc.data / "user" / ".copilot").exists()                  # the user's own Copilot folder untouched
