"""The hidden desktop (uiagent/background.py): the already-open rule, what a run started, the CLI. The Win32 side is
faked here (`FakeDesktops`); tests/integration/test_background.py runs it on real apps."""
import pytest

from uiagent import background as B

NPP = {"name": "Notepad++", "exe": r"C:\npp\notepad++.exe", "process": "notepad++.exe", "window": r"Notepad\+\+$"}


class FakeDesktops:
    """Windows on named desktops, and which desktop this process is on."""

    def __init__(self, monkeypatch, here="uiagent"):
        self.here, self.list, self.runs = here, [], []
        monkeypatch.delenv("UIAGENT_DESKTOP", raising=False)
        monkeypatch.setattr(B, "here", lambda: self.here)
        monkeypatch.setattr(B, "windows", lambda: list(self.list))
        monkeypatch.setattr(B, "run", self._run)

    def _run(self, args, desktop=None, tied=False):
        self.runs.append((list(args), desktop or B.name()))
        return 7

    def add(self, desktop, process="notepad++.exe", pid=10, title="notes.txt - Notepad++", visible=True):
        self.list.append({"desktop": desktop, "process": process, "pid": pid, "title": title, "visible": visible,
                          "enabled": True, "hwnd": pid * 10})


@pytest.fixture
def desks(monkeypatch):
    return FakeDesktops(monkeypatch)


@pytest.fixture
def started(monkeypatch):
    """The command lines that started an app (None: its exe alone)."""
    out = []
    monkeypatch.setattr("uiagent.studio.runs.launch", lambda app, command=None: out.append(command))
    return out


# ------------------------------------------------------------------ the already-open rule

def test_an_app_open_on_the_users_desktop_is_a_question_naming_the_flags(desks):
    desks.add("Default")
    with pytest.raises(B.AlreadyOpen) as e:
        B.check_open(NPP)
    assert "Notepad++" in str(e.value) and "pid 10" in str(e.value)
    assert "--use-open" in str(e.value) and "--new-instance" in str(e.value)


def test_the_question_names_the_users_copy_when_other_desktops_have_one_too(desks):
    desks.add("another-hidden-one", pid=9)
    desks.add("Default")
    with pytest.raises(B.AlreadyOpen, match=r"open on your desktop \(notepad\+\+\.exe, pid 10\)"):
        B.check_open(NPP)


def test_no_question_when_the_app_is_closed_or_already_in_the_background(desks):
    desks.add("Default", process="explorer.exe")
    B.check_open(NPP)
    desks.add("Default")
    desks.add("uiagent", pid=11)
    B.check_open(NPP)


def test_an_app_hidden_in_the_tray_counts_as_open(desks):
    desks.add("Default", visible=False, title="")
    with pytest.raises(B.AlreadyOpen):
        B.check_open(NPP)


def test_the_app_is_known_by_its_exe_name_when_it_names_no_process(desks):
    desks.add("Default", process="NOTEPAD++.EXE")
    with pytest.raises(B.AlreadyOpen):
        B.check_open({"exe": r"C:\npp\notepad++.exe"})


def test_an_app_known_only_by_its_window_title_is_matched_on_it(desks):
    desks.add("Default", title="other")
    B.check_open({"window": r"Notepad\+\+$"})
    desks.add("Default", title="a - Notepad++")
    with pytest.raises(B.AlreadyOpen):
        B.check_open({"window": r"Notepad\+\+$"})


# ------------------------------------------------------------------ starting an app

def test_start_refuses_an_app_open_elsewhere_and_starts_nothing(desks, started):
    desks.add("Default")
    with pytest.raises(B.AlreadyOpen):
        B.start(NPP)
    assert started == []


def test_start_new_instance_uses_the_profiles_command(desks, tmp_path, started):
    (tmp_path / "profile.json").write_text('{"new_instance": ["${app_exe}", "-multiInst"]}', encoding="utf-8")
    desks.add("Default")
    B.start({**NPP, "model_dir": str(tmp_path)}, new_instance=True)
    assert started == [[NPP["exe"], "-multiInst"]]


def test_a_uri_app_cannot_start_in_the_background(desks, started):
    with pytest.raises(RuntimeError, match="ms-settings:"):
        B.start({"name": "Settings", "exe": "ms-settings:"})
    assert started == []


# ------------------------------------------------------------------ what was started, and closing it

@pytest.fixture
def record(monkeypatch, tmp_path, desks):
    """started() on a record folder of its own, with pids 11 and 12 recorded; `alive` maps pid -> start time."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    alive = {11: 100, 12: 200}
    monkeypatch.setattr(B, "running_since", alive.get)
    d = tmp_path / "uiagent" / "background" / "uiagent"
    d.mkdir(parents=True)
    (d / "run.json").write_text('[{"pid": 11, "since": 100, "process": "notepad++.exe"},'
                                ' {"pid": 12, "since": 200, "process": "eclipse.exe"}]', encoding="utf-8")
    return alive


def test_started_lists_only_recorded_apps_that_still_run(record, desks):
    desks.add("uiagent", pid=11)
    desks.add("uiagent", pid=99, title="not ours")
    record[12] = 201                                      # the pid was given to another process since
    assert B.started() == [{"pid": 11, "process": "notepad++.exe", "windows": ["notes.txt - Notepad++"]}]


def test_close_asks_only_what_was_started(record, desks, monkeypatch):
    for pid in (11, 12, 99):
        desks.add("uiagent", pid=pid)
    asked = []
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: (asked.append(hwnd), record.pop(hwnd // 10)))
    closed, still = B.close()
    assert asked == [110, 120] and still == [] and [a["pid"] for a in closed] == [11, 12]


def test_a_window_behind_a_dialog_is_asked_once_the_dialog_is_gone(record, desks, monkeypatch):
    """Notepad++'s "Update Available" disables the main window: one `close` used to end only the dialog."""
    del record[12]
    desks.add("uiagent", pid=11)
    main = desks.list[0]
    desks.list.append({**main, "hwnd": 111, "title": "Update Available"})
    main["enabled"] = False
    asked = []

    def ask(hwnd):
        asked.append(hwnd)
        if hwnd == 111:
            desks.list.pop()
            main["enabled"] = True
        else:
            del record[11]
    monkeypatch.setattr(B, "_ask_to_close", ask)
    assert B.close(timeout=5)[1] == [] and asked == [111, 110]


def test_a_question_that_comes_up_on_closing_is_left_to_the_user(record, desks, monkeypatch):
    del record[12]
    desks.add("uiagent", pid=11)
    main, asked = desks.list[0], []

    def ask(hwnd):
        asked.append(hwnd)
        main["enabled"] = False
        desks.list.append({**main, "hwnd": 111, "title": "Save", "enabled": True})
    monkeypatch.setattr(B, "_ask_to_close", ask)
    assert [a["pid"] for a in B.close(timeout=1)[1]] == [11] and asked == [110]


def test_helpers_started_at_the_same_moment_may_both_leave_the_job(monkeypatch):
    allowed = []
    monkeypatch.setattr(B, "_let_leave", allowed.append)
    with B.outside():
        with B.outside():                       # as another thread does
            pass
        assert allowed[-1] is True              # the first one has not started its process yet
    assert allowed[-1] is False


def test_a_detached_start_meanwhile_does_not_stop_a_helper_leaving_the_job(monkeypatch, tmp_path):
    """The engine starts a session (`detach`) while a Script file run starts its child inside `outside()`: the run's child
    must still be allowed to leave the job (else its start is refused: Access is denied)."""
    allowed = []
    monkeypatch.setattr(B, "_let_leave", allowed.append)
    monkeypatch.setattr(B.kernel32, "CreateProcessW", lambda *a: True)
    monkeypatch.setattr(B.kernel32, "InitializeProcThreadAttributeList", lambda *a: True)
    monkeypatch.setattr(B.kernel32, "UpdateProcThreadAttribute", lambda *a: True)
    monkeypatch.setattr(B.kernel32, "DeleteProcThreadAttributeList", lambda *a: True)
    monkeypatch.setattr(B.kernel32, "CloseHandle", lambda *a: True)
    monkeypatch.setattr(B, "here", lambda: "uiagent")
    monkeypatch.setenv("UIAGENT_DESKTOP", "uiagent")
    with B.outside():
        B.detach(["session", "serve"], cwd=tmp_path)            # as another thread does
        assert allowed[-1] is True
    assert allowed[-1] is False


def test_an_app_that_does_not_close_is_exit_2_and_force_ends_it(record, desks, monkeypatch, capsys):
    desks.add("uiagent", pid=11)
    desks.add("uiagent", pid=12)
    monkeypatch.setattr(B, "_ask_to_close", lambda hwnd: record.pop(12) if hwnd == 120 else None)
    monkeypatch.setattr(B, "kill", record.pop)
    assert B.main(["close", "--timeout", "0"]) == 2
    out = capsys.readouterr()
    assert "closed eclipse.exe" in out.out and "still open: notepad++.exe" in out.out and "--force" in out.err
    assert B.main(["close", "--timeout", "0", "--force"]) == 0
    assert B.started() == []


def test_restarting_asks_when_the_user_opened_a_copy_meanwhile(record, desks, monkeypatch, tmp_path, started):
    """The new start could be handed over to the user's copy; nothing is closed before the answer."""
    from uiagent.studio import projects as PJ
    desks.add("uiagent", pid=11)
    desks.add("Default", pid=99)
    asked = []
    monkeypatch.setattr(B, "_ask_to_close", asked.append)
    with pytest.raises(B.AlreadyOpen, match="pid 99"):
        PJ.restart({**NPP, "model_dir": str(tmp_path)}, {"path": r"C:\work"})
    assert asked == [] and started == []


def test_restarting_on_another_project_leaves_the_users_copy_alone(record, desks, monkeypatch, tmp_path):
    from uiagent.studio import projects as PJ
    desks.add("uiagent", pid=11)
    desks.add("Default", pid=99)
    asked, started = [], []

    def ask(hwnd):
        asked.append(hwnd)
        record.pop(hwnd // 10)
        desks.list = [w for w in desks.list if w["hwnd"] != hwnd]
    monkeypatch.setattr(B, "_ask_to_close", ask)
    monkeypatch.setattr("uiagent.studio.runs.launch", lambda app, command=None: started.append(command))
    monkeypatch.setattr(PJ.subprocess, "run", lambda *a, **k: pytest.fail("taskkill would close the user's copy"))
    exe = r"C:\npp\notepad++.exe"
    PJ.restart({"name": "Notepad++", "exe": exe, "process": "notepad++.exe", "model_dir": str(tmp_path)},
               {"path": r"C:\work"}, new_instance=True)
    assert asked == [110] and started == [[exe, r"C:\work"]]


def test_restarting_closes_an_app_recorded_under_its_launcher(record, desks, monkeypatch, tmp_path):
    """notepad++.exe (13) behind a .cmd (11) that waits for it: the record knows the app by the .cmd."""
    record[13] = 300
    (tmp_path / "uiagent" / "background" / "uiagent" / "cmd.json").write_text(
        '[{"pid": 11, "since": 100, "process": "cmd.exe"},'
        ' {"pid": 13, "since": 300, "process": "notepad++.exe", "parent": 11}]', encoding="utf-8")
    (tmp_path / "uiagent" / "background" / "uiagent" / "run.json").unlink()
    desks.add("uiagent", pid=13)

    def ask(hwnd):
        record.pop(11)                                      # the .cmd ends with it
        record.pop(13)
        desks.list = [w for w in desks.list if w["hwnd"] != hwnd]
    monkeypatch.setattr(B, "_ask_to_close", ask)
    B.close_here(NPP)
    assert desks.list == [] and set(record) == {12}


def test_close_refuses_a_process_uiagent_did_not_start(record, capsys):
    assert B.main(["close", "99"]) == 1
    assert "99" in capsys.readouterr().err and len(B.started()) == 2


def test_close_runs_on_the_hidden_desktop(record, desks):
    desks.here = "Default"
    assert B.main(["close", "--force"]) == 7
    assert desks.runs == [(["background", "close", "--force"], "uiagent")]


# ------------------------------------------------------------------ the commands

@pytest.fixture
def script(tmp_path, monkeypatch, desks):
    """`test <script.json> --background` on the fake Script app, as an app folder whose exe is Notepad++'s."""
    import json
    from tests.unit.test_runlog import CREATE
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("UIAGENT_SCRIPT_BACKEND", "tests.unit.scriptapp:backend")
    monkeypatch.setattr(B, "track", lambda: None)
    f = tmp_path / "apps" / "npp" / "scripts" / "create" / "script.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({**CREATE, "app": {}}), encoding="utf-8")
    (tmp_path / "apps" / "npp" / "app.json").write_text(json.dumps(NPP), encoding="utf-8")
    return ["test", str(f), "--log", str(tmp_path / "log.jsonl"), "--start", "--background"]


def main(argv):
    from uiagent.__main__ import main as run
    return run(argv)


def test_background_runs_the_same_command_on_the_hidden_desktop(script, desks, tmp_path):
    desks.here = "Default"
    assert main(script) == 7
    assert desks.runs == [(script, "uiagent")] and not (tmp_path / "log.jsonl").exists()


def test_background_run_passes_and_says_what_stays_open(script, desks, monkeypatch, capsys):
    monkeypatch.setattr(B, "started", lambda: [{"pid": 11, "process": "notepad++.exe", "windows": []}])
    assert main(script) == 0
    out = capsys.readouterr().out
    assert "::done PASSED" in out
    assert "::open notepad++.exe (pid 11)" in out and "uiagent background close" in out


def test_a_failed_background_run_says_what_stays_open(script, desks, monkeypatch, capsys):
    monkeypatch.setattr(B, "started", lambda: [{"pid": 11, "process": "notepad++.exe", "windows": []}])
    monkeypatch.setenv("UIAGENT_SCRIPT_BACKEND", "tests.unit.test_background:no_backend")
    assert main(script) == 2
    assert "::open notepad++.exe (pid 11)" in capsys.readouterr().out


def no_backend(script):
    raise RuntimeError("UIA is broken")


def test_an_open_app_stops_the_run_with_the_question(script, desks, capsys):
    desks.add("Default")
    assert main(script) == 2
    out = capsys.readouterr().out
    assert out.startswith("::question ") and "--use-open" in out and "--new-instance" in out
    assert "::step" not in out and "# Failure report" not in out


def test_the_question_is_asked_without_start_too(script, desks, capsys):
    desks.add("Default")
    assert main([x for x in script if x != "--start"]) == 2
    assert "::question " in capsys.readouterr().out


def test_use_open_runs_in_the_open_app_on_the_users_desktop(script, desks, capsys):
    desks.here = "Default"
    desks.add("Default")
    assert main(script + ["--use-open"]) == 0
    assert desks.runs == [] and "::done PASSED" in capsys.readouterr().out


def test_without_background_nothing_looks_at_desktops(script, desks, monkeypatch):
    for f in ("windows", "here", "run", "track", "save", "started"):
        monkeypatch.setattr(B, f, lambda *a, **k: pytest.fail("background code ran"))
    assert main([x for x in script if x != "--background"]) == 0


@pytest.mark.parametrize("args", [["windows"], ["snapshot", "--window", "X"], ["tree", "--pid", "3", "--watch"],
                                  ["find", "--window", "X", "button"],
                                  ["describe", "--window", "X", "button"], ["menu", "--window", "X", "File"]])
def test_the_reading_commands_take_background(desks, args):
    desks.here = "Default"
    assert main([*args, "--background"]) == 7
    assert desks.runs == [([*args, "--background"], "uiagent")]


def test_run_script_takes_background(desks, monkeypatch):
    desks.here = "Default"
    args = ["run-script", "x.zip", "--param", "text=a", "--background"]
    assert main(args) == 7
    assert desks.runs == [(args, "uiagent")]
    # on the hidden desktop it runs the zip there, without the flag
    desks.here, got = "uiagent", []
    monkeypatch.setattr("uiagent.studio.exchange.run_zip", lambda path, rest: got.append((path, rest)) or 0)
    assert main(args) == 0
    assert got == [("x.zip", ["--param", "text=a"])] and len(desks.runs) == 1


def test_run_py_takes_background(desks, monkeypatch, tmp_path):
    desks.here = "Default"
    f = tmp_path / "s.py"
    f.write_text("import sys\nprint(sys.argv[1:])\n", encoding="utf-8")
    args = ["run-py", str(f), "--param", "a=1", "--background"]
    assert main(args) == 7
    assert desks.runs == [(args, "uiagent")]
    desks.here, seen = "uiagent", []
    monkeypatch.setattr("sys.argv", list(__import__("sys").argv))       # run-py sets it: restored afterwards
    monkeypatch.setattr("runpy.run_path", lambda path, run_name: seen.append((path, list(__import__("sys").argv))))
    monkeypatch.setattr(B, "track", lambda: None)
    monkeypatch.setattr(B, "save", lambda: None)
    assert main(args) == 0
    assert seen == [(str(f), [str(f), "--param", "a=1"])] and len(desks.runs) == 1


def test_a_started_apps_own_helper_processes_are_not_listed_while_it_runs(record):
    f = B._records() / "run.json"
    f.write_text('[{"pid": 11, "since": 100, "process": "eclipse.exe", "parent": 5},'
                 ' {"pid": 12, "since": 200, "process": "webview.exe", "parent": 11}]', encoding="utf-8")
    assert [a["pid"] for a in B.started()] == [11]
    del record[11]
    assert [a["pid"] for a in B.started()] == [12]


def test_an_app_started_through_a_wrapper_that_stays_is_closed_with_it(record, desks, monkeypatch):
    """`app.cmd` waits for the app: the window belongs to its child."""
    (B._records() / "run.json").write_text('[{"pid": 11, "since": 100, "process": "cmd.exe", "parent": 5},'
                                           ' {"pid": 12, "since": 200, "process": "app.exe", "parent": 11}]', encoding="utf-8")
    desks.add("uiagent", process="app.exe", pid=12, title="App")
    assert B.started() == [{"pid": 11, "process": "cmd.exe", "windows": ["App"]}]
    asked = []
    monkeypatch.setattr(B, "_ask_to_close", asked.append)
    monkeypatch.setattr(B, "kill", record.pop)
    closed, still = B.close(force=True, timeout=0)
    assert asked == [120] and [a["pid"] for a in closed] == [11] and still == [] and B.started() == []


# ------------------------------------------------------------------ the bundled profiles never use the user's settings (ticket 18)

def _bundled(app: str, tmp_path, monkeypatch) -> dict:
    """The workspace's bundled app, its App Model folder being the bundled one, with this test's data folder."""
    import json
    from pathlib import Path
    monkeypatch.setenv("UIAGENT_STUDIO_DIR", str(tmp_path / "studio"))
    folder = Path(__file__).resolve().parents[2] / "workspace" / "apps" / app
    info = json.loads((folder / "app.json").read_text(encoding="utf-8-sig"))
    return {"id": app, "exe": rf"C:\{app}\{app}.exe", **{k: v for k, v in info.items() if k != "exe"},
            "model_dir": str(folder)}


def test_the_bundled_notepad_plus_plus_starts_with_a_settings_folder_of_uiagents_own(tmp_path, monkeypatch):
    from uiagent.studio import runs as R
    a = _bundled("notepad-plus-plus", tmp_path, monkeypatch)
    own = tmp_path / "studio" / "app-settings" / "notepad-plus-plus"
    assert R.own_settings(a) == [a["exe"], "-multiInst", "-nosession", f"-settingsDir={own}"]
    assert R.new_instance_command(a) == R.own_settings(a)
    assert '"noUpdate">yes' in (own / "config.xml").read_text(encoding="utf-8")     # made on first use, no update check
    (own / "config.xml").write_text("kept", encoding="utf-8")
    R.own_settings(a)
    assert (own / "config.xml").read_text(encoding="utf-8") == "kept"                # and left alone afterwards


def test_the_bundled_excel_shares_the_users_settings_so_a_job_asks(tmp_path, monkeypatch):
    from uiagent.studio import runs as R
    a = _bundled("excel", tmp_path, monkeypatch)
    assert R.own_settings(a) is None                                  # Excel has no switch for another settings place
    assert R.new_instance_command(a) == [a["exe"], "/x"]              # --new-instance and the playground still use it


def test_the_bundled_eclipse_has_no_second_instance_so_a_job_asks(tmp_path, monkeypatch):
    from uiagent.studio import projects as PJ
    from uiagent.studio import runs as R
    a = _bundled("eclipse", tmp_path, monkeypatch)
    assert R.own_settings(a) is None and R.new_instance_command(a) is None
    assert PJ.start_command(a, {"path": r"D:\play"}) == [a["exe"], "-data", r"D:\play", "-nosplash"]


# ---- the exe's shape (docs/release.md, "The build"): a folder build is one process and unpacks nothing

def test_only_a_one_file_exe_unpacks_itself_to_a_temporary_folder():
    from uiagent.frozen import unpacks_to_temp
    assert unpacks_to_temp(r"C:\Users\me\AppData\Local\Temp\_MEI41322", r"C:\bin\uiagent.exe")
    assert not unpacks_to_temp(r"C:\bin\_internal", r"C:\bin\uiagent.exe")
    assert not unpacks_to_temp(r"C:\BIN\_internal", r"c:\bin\uiagent-studio.exe")


def test_from_a_folder_build_a_process_is_neither_tied_to_its_parent_nor_told_to_unpack(monkeypatch):
    from uiagent import frozen
    monkeypatch.setattr(frozen, "FROZEN", True)
    monkeypatch.setattr(frozen, "ONEFILE", False)

    def no(*a):
        raise AssertionError("a folder build has no unpacker to end with")
    monkeypatch.setattr(B, "_process", no)
    B.end_with_unpacker()
    assert "PYINSTALLER_RESET_ENVIRONMENT" not in B._detached_env(None)
    monkeypatch.setattr(frozen, "ONEFILE", True)
    assert B._detached_env(None)["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
