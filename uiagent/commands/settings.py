"""Studio's settings: show them, change them, list the tools a chat can use."""
from __future__ import annotations

from . import Failed

CHOICES = {"provider": ("copilot", "claude"), "sidebar": ("left", "right"), "copilot_signin": ("own", "shared")}


def register(group) -> None:
    group.command("show", show, "all settings")
    c = group.command("set", change, "change settings, for example: settings set provider=claude models.claude=opus")
    c.add_argument("values", nargs="+", metavar="KEY=VALUE",
                   help="lists are comma-separated; models.<provider>= (empty) means the provider's default")
    group.command("tools", tools, "the uiagent tools a chat can use, and whether each reads, learns or acts")


def show(ctx, a) -> dict:
    st = ctx.api.get("/api/state")["settings"]
    _print(ctx, st)
    return {"settings": st}


def _print(ctx, st: dict) -> None:
    for k, v in st.items():
        if isinstance(v, dict):
            for sub, x in v.items():
                ctx.say(f"{k}.{sub} = {x or ''}")
        else:
            ctx.say(f"{k} = {','.join(v) if isinstance(v, list) else v}")


def change(ctx, a) -> dict:
    st = ctx.api.get("/api/state")["settings"]
    patch: dict = {}
    for item in a.values:                           # everything is checked before anything is saved
        key, eq, value = item.partition("=")
        if not eq:
            raise Failed(f"{item!r} is not KEY=VALUE")
        head, _, sub = key.partition(".")
        if isinstance(st.get(head), dict) and sub in st[head]:
            patch.setdefault(head, {})[sub] = value or None
        elif key in st and not isinstance(st[key], dict):
            patch[key] = _value(ctx, key, value, st[key])
        else:
            known = [f"{k}.{s}" for k, v in st.items() if isinstance(v, dict) for s in v]
            raise Failed(f"no setting {key!r}; there are: {', '.join([k for k in st if not isinstance(st[k], dict)] + known)}")
    st = ctx.api.post("/api/settings", body=patch)
    _print(ctx, st)
    return {"settings": st}


def _value(ctx, key: str, value: str, now):
    if key in CHOICES and value not in CHOICES[key]:
        raise Failed(f"{key} is one of: {', '.join(CHOICES[key])}")
    if isinstance(now, int):
        if not value.isdigit():
            raise Failed(f"{key} is a number")
        return int(value)
    if key == "tools":
        chosen = [t.strip() for t in value.split(",") if t.strip()]
        unknown = set(chosen) - {t["name"] for t in ctx.api.get("/api/tools")["tools"]}
        if unknown:
            raise Failed(f"no such tool: {', '.join(sorted(unknown))} (uiagent settings tools)")
        return chosen
    return value


def tools(ctx, a) -> dict:
    found = ctx.api.get("/api/tools")["tools"]
    for t in found:
        ctx.say(f"{t['name']:<22} {t['kind']:<6} {' '.join(t['description'].split())[:90]}")
    return {"tools": found}
