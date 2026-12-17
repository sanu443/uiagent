"""Copilot CLI comes with uiagent (uiagent/copilotcli.py): which program is used, the pinned copy that `provider install
copilot` puts in uiagent's data folder (checked against its SHA-256 before it is unpacked and before it runs), its own
config folders, and what is said when there is none. A fake zip with a fake `copilot.exe` stands in for GitHub's; nothing
is downloaded and the user's own Copilot install and `~/.copilot` are never touched."""
import hashlib
import os
import sys
import tempfile
import zipfile

import pytest

from uiagent import copilotcli as C

from .test_studio import dirs  # noqa: F401 - fixture


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


EXE = b"MZ a fake copilot.exe"


@pytest.fixture
def pc(dirs, monkeypatch):  # noqa: F811
    """A PC with nothing: no UIAGENT_COPILOT, no copy, an empty PATH, and a fake release pinned instead of GitHub's."""
    for k in ("UIAGENT_COPILOT", "COPILOT_HOME", "COPILOT_CACHE_HOME", "COPILOT_AUTO_UPDATE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("PATH", str(dirs / "empty-path"))
    monkeypatch.setenv("USERPROFILE", str(dirs / "user"))
    (dirs / "user" / ".copilot").mkdir(parents=True)
    (dirs / "user" / ".copilot" / "config.json").write_text('{"lastLoggedInUser": {"login": "me"}}')
    good = dirs / "copilot-win32-x64.zip"
    with zipfile.ZipFile(good, "w") as z:
        z.writestr("copilot.exe", EXE)
    monkeypatch.setattr(C, "PIN", {**C.PIN, "version": "9.9.9", "zip_sha256": sha(good.read_bytes()),
                                    "exe_sha256": sha(EXE), "url": "https://example.invalid/copilot-win32-x64.zip"})
    monkeypatch.setattr(C, "_fetch", _offline)
    monkeypatch.setattr(C, "_warm_up", lambda cli: 0.0)          # the fake exe can't run
    return dirs


def zip_of(pc):
    return pc / "copilot-win32-x64.zip"


def _offline(url, dest, progress=None):
    raise OSError("no network")


def on_path(folder, name="copilot.cmd"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("@echo GitHub Copilot CLI 1.2.3\n")
    return folder / name


def test_nothing_there_says_what_is_missing_and_how_to_fix_it(pc):
    with pytest.raises(C.Missing) as e:
        C.find()
    said = str(e.value)
    assert "provider install copilot" in said and "--from" in said and C.PIN["url"] in said
    assert "UIAGENT_COPILOT" in said
    st = C.status()
    assert st["installed"] is False and st["source"] is None and "provider install copilot" in st["detail"]


def test_install_from_a_zip_keeps_the_copy_and_its_license_in_uiagent_s_data_folder(pc):
    cli = C.install(zip_of(pc))
    assert cli.source == "uiagent" and cli.version == "9.9.9"
    folder = pc / "studio" / "copilot" / "9.9.9"
    assert cli.path == str(folder / "copilot.exe") and (folder / "copilot.exe").read_bytes() == EXE
    assert "GitHub Copilot CLI License" in (folder / "LICENSE.md").read_text(encoding="utf-8")
    assert not cli.path.lower().startswith(tempfile.gettempdir().lower())
    assert C.find().path == cli.path                   # no network needed once it is there (_fetch is offline)
    assert C.install(zip_of(pc)).path == cli.path          # again: nothing changes


def test_a_zip_that_does_not_match_the_checksum_is_refused_and_nothing_is_kept(pc):
    bad = pc / "other.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("copilot.exe", b"MZ something else")
    with pytest.raises(C.Refused) as e:
        C.install(bad)
    assert "SHA-256" in str(e.value) and C.PIN["zip_sha256"] in str(e.value)
    assert not (pc / "studio" / "copilot" / "9.9.9").exists()
    with pytest.raises(C.Missing):
        C.find()


def test_a_copy_that_changed_on_disk_does_not_run(pc):
    path = C.install(zip_of(pc)).path
    with open(path, "ab") as f:
        f.write(b"!")
    with pytest.raises(C.Refused) as e:
        C.find()
    assert "checksum" in str(e.value) and "provider install copilot" in str(e.value)


def test_without_from_it_downloads_the_pinned_url_and_checks_that_too(pc, monkeypatch):
    got = []

    def fetch(url, dest, progress=None):
        got.append(url)
        dest.write_bytes(zip_of(pc).read_bytes())
    monkeypatch.setattr(C, "_fetch", fetch)
    assert C.install().source == "uiagent" and got == [C.PIN["url"]]


def test_a_failed_download_says_how_to_bring_the_zip_by_hand(pc):
    with pytest.raises(C.Refused) as e:
        C.install()
    said = str(e.value)
    assert "no network" in said and "--from" in said and C.PIN["url"] in said


def test_order_variable_then_setting_then_uiagent_s_copy_then_path(pc, monkeypatch):
    from uiagent.studio import store as S
    path_cli = on_path(pc / "bin")
    monkeypatch.setenv("PATH", str(pc / "bin"))
    assert (C.find().source, C.find().path) == ("PATH", str(path_cli))
    copy = C.install(zip_of(pc)).path
    assert (C.find().source, C.find().path) == ("uiagent", copy)
    setting = on_path(pc / "chosen", "my-copilot.cmd")
    S.save_settings({"copilot_path": str(setting)})
    assert (C.find().source, C.find().path) == ("setting", str(setting))
    variable = on_path(pc / "var", "copilot.cmd")
    monkeypatch.setenv("UIAGENT_COPILOT", str(variable))
    assert (C.find().source, C.find().path) == ("UIAGENT_COPILOT", str(variable))


def test_a_path_given_that_does_not_exist_is_an_error_not_a_fallback(pc, monkeypatch):
    C.install(zip_of(pc))
    monkeypatch.setenv("UIAGENT_COPILOT", str(pc / "nowhere.exe"))
    with pytest.raises(C.Missing) as e:
        C.find()
    assert "UIAGENT_COPILOT" in str(e.value) and "nowhere.exe" in str(e.value)


def test_vs_code_s_copilot_launcher_is_not_taken_for_the_cli(pc, monkeypatch):
    shim = on_path(pc / "Microsoft VS Code" / "bin" / "copilot-shim", "copilot.exe")
    real = on_path(pc / "later")
    monkeypatch.setenv("PATH", os.pathsep.join([str(shim.parent), str(real.parent)]))
    assert C.find().path == str(real)
    monkeypatch.setenv("PATH", str(shim.parent))
    with pytest.raises(C.Missing):
        C.find()


def test_status_names_the_program_its_source_and_version(pc, monkeypatch):
    C.install(zip_of(pc))
    st = C.status()
    assert st["installed"] and st["source"] == "uiagent" and st["version"] == "9.9.9" and st["path"].endswith("copilot.exe")
    monkeypatch.setenv("UIAGENT_COPILOT", str(on_path(pc / "var")))
    st = C.status()
    assert st["source"] == "UIAGENT_COPILOT" and st["version"] == "1.2.3"


def test_the_version_is_read_once_until_the_program_changes(pc, monkeypatch):
    """Every `GET /api/state` (each command, the page) shows it: starting `copilot --version` each time cost 0.5 s."""
    exe = on_path(pc / "bin")
    monkeypatch.setenv("PATH", str(exe.parent))
    starts = []
    real = C.subprocess.run
    monkeypatch.setattr(C.subprocess, "run", lambda *a, **kw: starts.append(a) or real(*a, **kw))
    first = C.status()["version"]
    assert first and C.status()["version"] == first and len(starts) == 1
    exe.write_text(exe.read_text(encoding="utf-8").replace(first, "9.8.76"), encoding="utf-8")
    assert C.status()["version"] == "9.8.76" and len(starts) == 2
    now = C.time.monotonic()
    monkeypatch.setattr(C.time, "monotonic", lambda: now + C.VERSION_KEPT + 1)      # a launcher of a copy upgraded elsewhere
    assert C.status()["version"] == "9.8.76" and len(starts) == 3


def test_it_runs_with_its_own_config_folders_and_never_updates_itself(pc):
    env = C.install(zip_of(pc)).env
    assert env["COPILOT_HOME"] == str(pc / "studio" / "copilot" / "home")
    assert env["COPILOT_CACHE_HOME"] == str(pc / "studio" / "copilot" / "cache")
    assert env["COPILOT_AUTO_UPDATE"] == "false"
    assert (pc / "user" / ".copilot" / "config.json").read_text() == '{"lastLoggedInUser": {"login": "me"}}'
    assert not (pc / "user" / "AppData").exists()


def test_the_user_may_share_the_sign_in_of_their_own_copilot(pc, monkeypatch):
    from uiagent.studio import store as S
    C.install(zip_of(pc))
    S.save_settings({"copilot_signin": "shared"})
    env = C.find().env
    assert env["COPILOT_HOME"] == str(pc / "user" / ".copilot")
    assert env["COPILOT_CACHE_HOME"] == str(pc / "studio" / "copilot" / "cache")     # the cache stays uiagent's
    monkeypatch.setenv("COPILOT_HOME", str(pc / "elsewhere"))
    assert C.find().env["COPILOT_HOME"] == str(pc / "elsewhere")


def test_without_a_studio_folder_override_the_copy_goes_to_localappdata(pc, monkeypatch):
    monkeypatch.delenv("UIAGENT_STUDIO_DIR")
    monkeypatch.setenv("LOCALAPPDATA", str(pc / "lad"))
    assert C.install(zip_of(pc)).path == str(pc / "lad" / "uiagent" / "copilot" / "9.9.9" / "copilot.exe")


if sys.platform != "win32":
    pytestmark = pytest.mark.skip("Windows only")
