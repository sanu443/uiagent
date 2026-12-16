"""JSON files written atomically and read while another process swaps them in: Studio's store (studio/store.py) and the
session records (sessions.py) share them."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path


def read_json(p: Path, default, wait: float = 1):
    """The JSON in `p`, else `default`. Windows refuses an open for an instant while `replace_file` swaps the file in, so
    a refused read tries again for up to `wait` seconds instead of reading as missing."""
    end = time.monotonic() + wait
    while True:
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except PermissionError:
            if time.monotonic() > end:
                return default
            time.sleep(0.02)
        except (OSError, ValueError):
            return default


def replace_file(tmp, p: Path, wait: float = 3) -> None:
    """os.replace, which Windows refuses while anyone is reading `p`: another process does so for an instant."""
    end = time.monotonic() + wait
    while True:
        try:
            return os.replace(tmp, p)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.02)


def write_json(p: Path, obj) -> None:
    """Atomic write through a uniquely named temp file next to `p` (concurrent writers never share a temp)."""
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(obj, indent=1, ensure_ascii=False))
        replace_file(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
