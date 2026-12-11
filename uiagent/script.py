"""Helpers for Scripts: deterministic Python files that drive an app with no LLM.

A Script is one .py file. Its first line is a header that Studio reads (title, group, params, status):

    # uiagent-script: {"title": "Create a Java project", "group": "Projects", "params": {"project": "Demo"}, "status": "draft"}
    from uiagent.script import params, step
    from uiagent.session import Session

    P = params({"project": "Demo"})
    s = Session()
    with step("attach"):
        s.attach(window="Eclipse", timeout=10)
    with step("open the wizard"):
        s.act("menu", value="File > New > Java Project")

Run it:  py scripts/projects/create_java_project.py --param project=Demo
Values come from: header defaults < the Parameter file `<name>.params.json` next to the script <
UIAGENT_PARAMS (JSON) < `--param name=value`.
Each step prints one line `::step <ok|fail> <seconds> <name>` that Studio turns into a step list.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from contextlib import contextmanager

HEADER = re.compile(r"^#\s*uiagent-script:\s*(\{.*\})\s*$")


def header(text: str) -> dict:
    """The metadata in a Script's first line, or {} if it has none."""
    first = text.lstrip("﻿").split("\n", 1)[0].rstrip("\r")
    m = HEADER.match(first)
    if not m:
        return {}
    try:
        meta = json.loads(m.group(1))
    except ValueError:
        return {}
    return meta if isinstance(meta, dict) else {}


def with_header(text: str, meta: dict) -> str:
    """`text` with its header line replaced by (or prefixed with) `meta`."""
    line = "# uiagent-script: " + json.dumps(meta, ensure_ascii=False)
    if header(text):
        return line + ("\n" + text.split("\n", 1)[1] if "\n" in text else "\n")
    return line + "\n" + text


def params(defaults: dict, argv=None, script: str = None) -> dict:
    """Defaults < Parameter file next to the script < UIAGENT_PARAMS (JSON) < `--param name=value`."""
    out = dict(defaults)
    script = script or (sys.argv[0] if sys.argv and sys.argv[0] else "")
    if script.endswith(".py"):
        pf = script[:-3] + ".params.json"
        if os.path.isfile(pf):
            with open(pf, encoding="utf-8") as f:
                out.update(json.load(f))
    env = os.environ.get("UIAGENT_PARAMS")
    if env:
        out.update(json.loads(env))
    args = sys.argv[1:] if argv is None else argv
    for i, a in enumerate(args):
        if a == "--param" and i + 1 < len(args) and "=" in args[i + 1]:
            k, v = args[i + 1].split("=", 1)
            out[k] = v
    return out


@contextmanager
def step(name: str):
    """Times one step and prints `::step ok|fail <s> <name>`; a failure ends the Script with exit code 1."""
    t = time.time()
    try:
        yield
    except Exception as e:
        print(f"::step fail {time.time() - t:.2f} {name}", flush=True)
        print(f"::error {type(e).__name__}: {e}", flush=True)
        raise SystemExit(1)
    print(f"::step ok {time.time() - t:.2f} {name}", flush=True)
