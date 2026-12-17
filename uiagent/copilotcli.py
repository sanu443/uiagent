"""Copilot CLI comes with uiagent: which `copilot` program runs, the pinned copy kept in uiagent's data folder, and the
environment it runs in. Every place that starts Copilot CLI asks `find()` (docs/copilot-cli.md).

    cli = find()                     # Cli(path, source, version, env); raises Missing / Refused (exit 1 in a command)
    subprocess.run([cli.path, ...], env=cli.environ())

Order: `UIAGENT_COPILOT`, the setting `copilot_path`, uiagent's own copy, then `copilot` on PATH (never VS Code's
`copilot-shim` launcher). uiagent's copy is GitHub's official `copilot-win32-x64.zip` of the version in PIN, put there only
by `install()` (the command `provider install copilot [--from ZIP]`), never by a command that merely needs Copilot: an agent
must not wait on a 152 MB download it did not ask for. The zip is checked against PIN before it is unpacked, the exe
before it runs (once per process). Folder: `<data>/copilot/<version>/copilot.exe` with the CLI's LICENSE.md, where <data> is
UIAGENT_STUDIO_DIR when that is set, else %LOCALAPPDATA%\\uiagent. Never %TEMP%.

Whichever program runs, it gets uiagent's own COPILOT_CACHE_HOME (the CLI unpacks itself there on its first start, and
would otherwise run a newer version found in the user's cache), COPILOT_AUTO_UPDATE=false, and uiagent's own COPILOT_HOME
(sign-in, settings) unless the setting `copilot_signin` is `shared`: then the user's own (their COPILOT_HOME, else
~/.copilot). Nothing here writes to the user's Copilot folders. The GitHub tokens Copilot reads from the environment
(TOKEN_VARS) are left out of the child's environment, so a `GH_TOKEN` of the user's never overrides the sign-in made through
uiagent, unless the setting `copilot_token_env` names that variable (`provider connect copilot --use-env NAME`).
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# The pinned release (github.com/github/copilot-cli, SHA256SUMS.txt of the tag; the exe's hash measured from that zip).
PIN = {
    "version": "1.0.127",
    "url": "https://github.com/github/copilot-cli/releases/download/v1.0.127/copilot-win32-x64.zip",
    "zip_sha256": "f69c2f743bb9ae99e8b7b6fc6af4d756c0067c96160119264fe4b037598e9355",
    "zip_size": 152321131,
    "exe_sha256": "9540b66d6b1c0a0d1eb0ffbc94341f5619fe35e4979246c714930f0d7d826aa5",
}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Copilot CLI takes a token from these, in this order, over any stored sign-in (`copilot login --help`).
TOKEN_VARS = ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")


class Missing(RuntimeError):
    """No Copilot CLI to run; the text says what to do."""


class Refused(RuntimeError):
    """A copy or a zip that does not match PIN, or a download that failed; the text says what to do."""


@dataclass
class Cli:
    path: str
    source: str                         # "UIAGENT_COPILOT", "setting", "uiagent" or "PATH"
    version: Optional[str] = None       # known without running it only for uiagent's copy
    env: dict = field(default_factory=dict)
    first_start: Optional[float] = None  # seconds of its first start, after install()
    token_env: str = ""                 # the one of TOKEN_VARS the user chose as the sign-in (setting copilot_token_env)

    def environ(self) -> dict:
        """The whole environment to run it with: this process's, without TOKEN_VARS (but the chosen one), plus env."""
        return {**{k: v for k, v in os.environ.items() if k.upper() not in TOKEN_VARS or k.upper() == self.token_env},
                **self.env}


def data_dir() -> Path:
    """Where uiagent keeps its copy and the CLI's own folders."""
    studio = os.environ.get("UIAGENT_STUDIO_DIR")
    if studio:
        return Path(studio) / "copilot"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "uiagent" / "copilot"


def bundled() -> Path:
    return data_dir() / PIN["version"] / "copilot.exe"


def _settings() -> dict:
    try:
        from .studio import store
        return store.settings()
    except Exception:  # a broken settings file must not hide Copilot
        return {}


def child_env(settings: Optional[dict] = None) -> dict:
    """The variables every Copilot CLI that uiagent starts gets, on top of its own environment."""
    s = _settings() if settings is None else settings
    if s.get("copilot_signin") == "shared":
        home = os.environ.get("COPILOT_HOME") or str(Path(os.environ.get("USERPROFILE") or Path.home()) / ".copilot")
    else:
        home = str(data_dir() / "home")
    return {"COPILOT_HOME": home, "COPILOT_CACHE_HOME": str(data_dir() / "cache"), "COPILOT_AUTO_UPDATE": "false"}


def env_tokens() -> list:
    """Which of TOKEN_VARS are set in this process's environment (names only)."""
    return [k for k in TOKEN_VARS if os.environ.get(k)]


def token_env(settings: Optional[dict] = None) -> str:
    s = _settings() if settings is None else settings
    name = (s.get("copilot_token_env") or "").upper()
    return name if name in TOKEN_VARS else ""


def missing_text() -> str:
    return (f"Copilot CLI is not here. Get the copy that comes with uiagent: `uiagent provider install copilot` (downloads "
            f"{PIN['zip_size'] // 1_000_000} MB from github.com). Without network: download {PIN['url']} in a browser, "
            f"then `uiagent provider install copilot --from <that zip>`. Or name a copilot.exe in UIAGENT_COPILOT or "
            f"`uiagent settings set copilot_path=<path>`.")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


VERSION_KEPT = 300.0                    # seconds a version read from the program is believed (a launcher may start a newer copy)
_versions: dict = {}                    # path -> (size, mtime, when it was read, version) of a program asked for its version
_checked: dict = {}                     # path -> (size, mtime) of an exe whose hash matched in this process


def _verify(exe: Path) -> None:
    st = exe.stat()
    key = (st.st_size, st.st_mtime_ns)
    if _checked.get(str(exe)) == key:
        return
    if _sha256(exe) != PIN["exe_sha256"]:
        raise Refused(f"{exe} does not match its checksum (SHA-256 {PIN['exe_sha256']}): it was changed after it was "
                      f"installed, so it is not run. Put it back: `uiagent provider install copilot`.")
    _checked[str(exe)] = key


def _is_shim(path: Path) -> bool:
    return any(part.lower() == "copilot-shim" for part in path.parts)


def on_path() -> Optional[Path]:
    """The first `copilot` on PATH that is not a launcher of another program (VS Code's copilot-shim)."""
    exts = [e for e in os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(os.pathsep) if e]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        if not folder:
            continue
        for ext in exts:
            p = Path(folder) / f"copilot{ext.lower()}"
            if p.is_file() and not _is_shim(p):
                return p
    return None


def find(settings: Optional[dict] = None) -> Cli:
    """The Copilot CLI to run, in the documented order. Raises Missing (nothing usable) or Refused (a changed copy)."""
    s = _settings() if settings is None else settings
    env = child_env(s)
    for source, given in (("UIAGENT_COPILOT", os.environ.get("UIAGENT_COPILOT")), ("setting", s.get("copilot_path"))):
        if given:
            if not Path(given).is_file():
                where = "UIAGENT_COPILOT" if source == "UIAGENT_COPILOT" else "the setting copilot_path"
                raise Missing(f"{where} names {given}, which does not exist. Fix it, or clear it to use the copy that "
                              f"comes with uiagent.")
            return Cli(str(given), source, None, env, token_env=token_env(s))
    own = bundled()
    if own.is_file():
        _verify(own)
        return Cli(str(own), "uiagent", PIN["version"], env, token_env=token_env(s))
    found = on_path()
    if found:
        return Cli(str(found), "PATH", None, env, token_env=token_env(s))
    raise Missing(missing_text())


def version_of(cli: Cli) -> Optional[str]:
    """`copilot --version`, read from the program (uiagent's copy: the pinned version, without starting it). Kept for
    `VERSION_KEPT` while its file is the same: every `GET /api/state` asks, and a start costs about 0.5 s."""
    if cli.version:
        return cli.version
    try:
        st = os.stat(cli.path)
        kept = _versions.get(cli.path)
        if kept and kept[:2] == (st.st_size, st.st_mtime_ns) and time.monotonic() - kept[2] < VERSION_KEPT:
            return kept[3]
        p = subprocess.run([cli.path, "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=60, env=cli.environ(), creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"\d+\.\d+\.\d+[^\s.,;]*", p.stdout + p.stderr)
    if m:
        _versions[cli.path] = (st.st_size, st.st_mtime_ns, time.monotonic(), m.group(0))
    return m.group(0) if m else None


def status() -> dict:
    """What `provider status` shows about the program: installed, source, path, version, detail (the fix when missing)."""
    try:
        cli = find()
    except (Missing, Refused) as e:
        return {"installed": False, "source": None, "path": None, "version": None, "detail": str(e)}
    return {"installed": True, "source": cli.source, "path": cli.path, "version": version_of(cli), "detail": "",
            "copilot_home": cli.env["COPILOT_HOME"]}


# --------------------------------------------------------------------------- install

def _fetch(url: str, dest: Path, progress: Optional[Callable[[int, int], None]] = None) -> None:
    """Download url to dest (urllib follows GitHub's redirect and uses the system proxy settings)."""
    req = urllib.request.Request(url, headers={"User-Agent": "uiagent"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total, done = int(r.headers.get("Content-Length") or 0), 0
        for block in iter(lambda: r.read(1 << 20), b""):
            f.write(block)
            done += len(block)
            if progress:
                progress(done, total)


def _warm_up(cli: Cli) -> float:
    """Start the new copy once (`--version`): it unpacks itself into its cache on the first start. Returns the seconds."""
    t = time.monotonic()
    subprocess.run([cli.path, "--version"], capture_output=True, timeout=300, env=cli.environ(),
                   creationflags=NO_WINDOW)
    return time.monotonic() - t


def install(from_zip=None, progress: Optional[Callable[[int, int], None]] = None) -> Cli:
    """Put the pinned Copilot CLI into uiagent's data folder, from `from_zip` or downloaded from PIN's URL. Nothing is
    kept unless the zip's SHA-256 matches. Already there and intact: nothing happens. Raises Refused."""
    from .copilot_license import TEXT
    target = bundled()
    if target.is_file():
        try:
            _verify(target)
            return _cli(target)
        except Refused:
            pass                                       # changed on disk: installed again below
    folder = target.parent
    folder.parent.mkdir(parents=True, exist_ok=True)
    work = folder.parent / f".{PIN['version']}.part"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    try:
        if from_zip:
            zipped = Path(from_zip)
            if not zipped.is_file():
                raise Refused(f"no file {zipped}")
        else:
            zipped = work / "copilot-win32-x64.zip"
            try:
                _fetch(PIN["url"], zipped, progress)
            except OSError as e:
                raise Refused(f"the download of {PIN['url']} failed ({e}). Download it in a browser, then: "
                              f"`uiagent provider install copilot --from <that zip>`") from None
        got = _sha256(zipped)
        if got != PIN["zip_sha256"]:
            raise Refused(f"{zipped.name} is not Copilot CLI {PIN['version']} for Windows x64: its SHA-256 is {got}, "
                          f"expected {PIN['zip_sha256']} ({PIN['url']}). Nothing was installed.")
        with zipfile.ZipFile(zipped) as z:
            z.extract("copilot.exe", work)
        (work / "LICENSE.md").write_text(TEXT, encoding="utf-8")
        if _sha256(work / "copilot.exe") != PIN["exe_sha256"]:
            raise Refused("copilot.exe in the zip does not match its checksum. Nothing was installed.")
        if not from_zip:
            zipped.unlink()
        shutil.rmtree(folder, ignore_errors=True)
        work.rename(folder)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    cli = _cli(target)
    _checked.pop(str(target), None)
    _verify(target)
    cli.first_start = _warm_up(cli)
    return cli


def _cli(target: Path) -> Cli:
    return Cli(str(target), "uiagent", PIN["version"], child_env(), token_env=token_env())
