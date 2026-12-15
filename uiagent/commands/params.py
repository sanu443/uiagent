"""Parameter files (named sets of values) of a Script: list, create, change, delete; the Author's or this PC's."""
from __future__ import annotations

from ..script import TRUE, coerce_value
from . import Failed, read_json

FALSE = ("false", "0", "no", "off", "")


def register(group) -> None:
    _script(group.command("list", list_files, "both scopes' files: author/... ship with the Script, operator/... stay here"))
    c = _script(group.command("create", create, "a new Parameter file; a value left out comes from the Script's default"))
    c.add_argument("name")
    c.add_argument("--scope", choices=("author", "operator"), default="author",
                   help="author (default): ships with the Script; operator: stays on this PC")
    _values(c)
    c = _script(group.command("change", change, "change values, the name or the default; what you leave out stays"))
    c.add_argument("parameter_file", metavar="SCOPE/ID", help="as `params list` shows it, for example author/small")
    c.add_argument("--name", help="rename it (its id stays)")
    _values(c)
    c.add_argument("--unset", action="append", default=[], metavar="NAME", help="back to the Script's default")
    c.add_argument("--default-here", action="store_true",
                   help="use it by default on this PC (the Operator's choice, which wins over the Author's)")
    c = _script(group.command("delete", delete, "delete a Parameter file"))
    c.add_argument("parameter_file", metavar="SCOPE/ID")


def _script(c):
    c.add_argument("app")
    c.add_argument("script", help="the Script's id")
    return c


def _values(c) -> None:
    c.add_argument("--value", action="append", default=[], metavar="NAME=VALUE",
                   help="checkbox: true or false; checklist: a,b,c or a JSON list")
    c.add_argument("--file", metavar="JSON", help="values from a JSON object in a file (- for stdin); --value wins")
    c.add_argument("--default", action="store_true",
                   help="make it the default of its scope: an author file's default ships with the Script")


def _files(ctx, a) -> list:
    return ctx.api.get("/api/apps/{}/scripts/{}/sets", a.app, a.script)["sets"]


def _ref(x: dict) -> str:
    return f"{x['scope']}/{x['id']}"


def _line(x: dict) -> str:
    values = ", ".join(f"{k}={v!r}" for k, v in x["values"].items())
    return f"{_ref(x):<24} {x['name']}{' (default)' if x['default'] else ''}  {values}"


def _find(ctx, a) -> dict:
    files = _files(ctx, a)
    for x in files:
        if _ref(x) == a.parameter_file:
            return x
    raise Failed(f"no Parameter file {a.parameter_file!r}; there are: {', '.join(map(_ref, files)) or 'none'}")


def _given(ctx, a) -> dict:
    """The values of --file and --value, each as its Parameter's kind holds it."""
    out = read_json(a.file, "Parameter values") if a.file else {}
    for item in a.value:
        name, eq, value = item.partition("=")
        if not eq:
            raise Failed(f"{item!r} is not NAME=VALUE")
        out[name] = value
    names = {*out, *getattr(a, "unset", [])}
    if not names:
        return {}
    kinds = {p["name"]: p["kind"] for p in
             ctx.api.get("/api/apps/{}/scripts/{}", a.app, a.script)["script"]["params"]}
    unknown = sorted(names - set(kinds))
    if unknown:
        raise Failed(f"the Script has no Parameter {', '.join(unknown)}; it has: {', '.join(kinds) or 'none'}")
    for name, v in out.items():
        if kinds[name] == "checkbox" and str(v).strip().lower() not in (*TRUE, *FALSE):
            raise Failed(f"{name} is a checkbox: true or false, not {v!r}")
    return {k: coerce_value(kinds[k], v) for k, v in out.items()}


def list_files(ctx, a) -> dict:
    files = _files(ctx, a)
    for x in files:
        ctx.say(_line(x))
    if not files:
        ctx.say("no Parameter files: a run uses the Script's own defaults")
    return {"files": files}


def create(ctx, a) -> dict:
    body = {"scope": a.scope, "name": a.name, "values": _given(ctx, a), "default": a.default}
    return _saved(ctx, a, "created", ctx.api.post("/api/apps/{}/scripts/{}/sets", a.app, a.script, body=body))


def change(ctx, a) -> dict:
    if not (a.name or a.value or a.file or a.unset or a.default or a.default_here):
        raise Failed("nothing to change: give --name, --value, --file, --unset, --default or --default-here")
    if a.default and a.default_here:
        raise Failed("--default or --default-here, not both")
    now = _find(ctx, a)
    body: dict = {}
    if a.name:
        body["name"] = a.name
    if a.value or a.file or a.unset:
        body["values"] = {k: v for k, v in {**now["values"], **_given(ctx, a)}.items() if k not in a.unset}
    if a.default or a.default_here:
        body.update(default=True, by="operator" if a.default_here else now["scope"])
    return _saved(ctx, a, "changed",
                  ctx.api.post("/api/apps/{}/scripts/{}/sets/{}/{}", a.app, a.script, now["scope"], now["id"], body=body))


def _saved(ctx, a, what: str, rec: dict) -> dict:
    ctx.say(f"{what} {_line(rec)}")
    if a.default and not rec["default"]:
        used = next((_ref(x) for x in _files(ctx, a) if x["default"]), None)
        ctx.say(f"It is the Author's default now, but this PC keeps using its own choice: {used}")
    return {"file": rec}


def delete(ctx, a) -> dict:
    rec = _find(ctx, a)
    ctx.api.delete("/api/apps/{}/scripts/{}/sets/{}/{}", a.app, a.script, rec["scope"], rec["id"])
    ctx.say(f"deleted {_ref(rec)}")
    return {"file": rec}
