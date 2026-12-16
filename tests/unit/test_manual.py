"""AGENT_MANUAL.md is all an agent with only the exe has. It puts the API first: finding the engine, the contract, the API
REFERENCE (each route with what it does and an example; that every route is in it: test_api_reference.py), the MCP tools,
then the command line. Its COMMAND REFERENCE holds every command the parsers accept, with its options, what it does, an
example that those parsers take, and the exit codes of its group."""
import argparse
import json
import re
import shlex
from pathlib import Path

import pytest

from uiagent import __main__ as M
from uiagent import background, commands, headless
from uiagent import script as SC
from uiagent.studio import author

from . import routes as R

MANUAL = (Path(__file__).resolve().parents[2] / "AGENT_MANUAL.md").read_text(encoding="utf-8")
OWN = {"test": headless.test_parser, "report": headless.report_parser, "mcp-config": headless.mcp_config_parser,
       "background": background.parser, "author": author.parser}          # __main__ hands these their arguments unread
SHARED = {"--json", "--url", "--help"}                                  # said once, at the start of the reference
CALL = {"--args", "--session", "--background"}                          # said once, in the section of `call`
INTERNAL = {"session serve"}


HIDDEN = {"studio": {"--auto": "only the engine starts Studio with it (no window, no question); docs/commands.md"}}
MCP_SECTION = "## MCP TOOLS"


def M_TOOLS() -> list:
    """What the MCP server answers to tools/list: (name, description, input schema), read now, so a new tool shows up."""
    from uiagent import mcp_server
    return list(mcp_server.TOOLS)


def _subcommands(ap) -> dict:
    return next((a.choices for a in ap._actions if isinstance(a, argparse._SubParsersAction)), {})


def _options(p) -> set:
    """The long options; for a command that hands its arguments on, the ones its help names."""
    out = set()
    for a in p._actions:
        if a.help == argparse.SUPPRESS:
            continue
        if a.nargs == argparse.REMAINDER:
            out |= set(re.findall(r"--[a-z][a-z-]+", a.help or ""))
        out |= {o for o in a.option_strings if o.startswith("--")
                and not (isinstance(a, argparse.BooleanOptionalAction) and o.startswith("--no-"))}
    return out


def _accepted() -> dict:
    """Every command: {"script save": (its parser, its options without the shared ones)}."""
    out = {}
    for name, p in _subcommands(M.parser()).items():
        if name not in OWN:
            out[name] = (p, _options(p) - {"--help"})
    for name, make in OWN.items():
        p = make()
        for sub, q in _subcommands(p).items():
            out[f"{name} {sub}"] = (q, _options(q) - (SHARED if name == "author" else {"--help"}))
        if not _subcommands(p):
            out[name] = (p, _options(p) - {"--help"})
    for group in commands.names():
        for sub, q in _subcommands(commands.parser(group)).items():
            out[f"{group} {sub}"] = (q, _options(q) - SHARED - (CALL if group == "call" else set()))
    return {k: v for k, v in out.items() if k not in INTERNAL}


def reference(manual: str) -> tuple:
    """({command: (usage, what it does, [example, ...])}, {section title: its text}) of the COMMAND REFERENCE: in its code
    blocks a command's usage is a line at the margin and all that belongs to it is indented."""
    body = re.split(r"^## ", manual.split("\n## COMMAND REFERENCE\n", 1)[1], flags=re.M)[0] \
        if "\n## COMMAND REFERENCE\n" in manual else ""
    sections = {s.split("\n", 1)[0].strip("` "): s for s in re.split(r"^### ", body, flags=re.M)[1:]}
    out: dict = {}
    for block in re.findall(r"^```\n(.*?)^```", body, flags=re.M | re.S):
        for entry in re.split(r"\n(?=\S)", block.strip("\n")):
            lines = entry.splitlines()
            cut = next((i for i, x in enumerate(lines) if i and not x.startswith("     ")), len(lines))   # a long usage goes on
            usage, rest = " ".join(x.strip() for x in lines[:cut]), [x.strip() for x in lines[cut:]]
            words = usage.split()
            two = words[0] in (*commands.names(), "background", "author")
            out[" ".join(words[:2] if two else words[:1])] = (
                usage, " ".join(x for x in rest if not x.startswith("uiagent.exe ")),
                [x for x in rest if x.startswith("uiagent.exe ")])
    return out, sections


def problems(manual: str, accepted: dict) -> list:
    written, sections = reference(manual)
    out = [f"{c}: not in the manual's COMMAND REFERENCE" for c in sorted(set(accepted) - set(written))]
    out += [f"{c}: in the manual, but there is no such command" for c in sorted(set(written) - set(accepted))]
    for c in sorted(set(written) & set(accepted)):
        usage, does, examples = written[c]
        named = set(re.findall(r"--[a-z][a-z-]+", usage.replace("--[no-]", "--")))
        options = accepted[c][1]
        out += [f"{c}: {o} is not in its usage" for o in sorted(options - named)]
        out += [f"{c}: its usage has {o}, which it does not take" for o in sorted(named - options)]
        if len(does) < 10:
            out.append(f"{c}: what does it do?")
        if not any(_is(c, e) for e in examples):
            out.append(f"{c}: no example")
    out += [f"section {t}: no exit codes" for t, s in sections.items() if "Exit" not in s]
    out += [f"section {t}: its first paragraph should say what the group is for, the exit codes come after it"
            for t, s in sections.items() if "Exit" in s.split("\n", 1)[-1].strip().split("\n\n", 1)[0]]
    start = manual.split("\n## COMMAND REFERENCE\n", 1)[-1].split("\n### ", 1)[0]
    out += [f"{o}: not at the start of the reference" for o in sorted(SHARED - {"--help"}) if o not in start]
    out += [f"call: {o} is not in its section" for o in sorted(CALL) if o not in sections.get("call", "").split("```")[0]]
    return out


def mcp_problems(manual: str, tools: list) -> list:
    """Each tool is named in the prose section The MCP tools, and its `call` entry names each of its arguments as an option
    (`interactive_only` = `--interactive-only`)."""
    written, _ = reference(manual)
    prose = manual.split(f"\n{MCP_SECTION}\n", 1)[-1].split("\n## ", 1)[0] if MCP_SECTION in manual else ""
    out = []
    for name, _, schema in tools:
        if not re.search(rf"`{name}`", prose):
            out.append(f"{name}: not in the manual's section {MCP_SECTION[3:]}")
        entry = written.get(f"call {name}")
        if entry is None:
            out.append(f"{name}: no `call {name}` in the COMMAND REFERENCE")
            continue
        named = set(re.findall(r"--[a-z][a-z-]+", entry[0].replace("--[no-]", "--")))
        out += [f"{name}: argument {a} (--{a.replace('_', '-')}) is not in the usage of `call {name}`"
                for a in sorted(schema.get("properties", {})) if f"--{a.replace('_', '-')}" not in named]
    return out


def hidden_problems(accepted: dict) -> list:
    """An option hidden from --help is left out of the manual only when HIDDEN says why."""
    return [f"{c}: {o} is hidden from --help and from HIDDEN"
            for c, (p, _) in sorted(accepted.items()) for a in p._actions if a.help == argparse.SUPPRESS
            for o in a.option_strings if o not in HIDDEN.get(c, {})]


def _words(example: str) -> list:
    """The example as a shell gives it: backslashes are only characters, two spaces and # start a comment."""
    lex = shlex.shlex(example.split("   #")[0], posix=True, punctuation_chars=False)
    lex.whitespace_split, lex.escape, lex.commenters = True, "", ""
    return list(lex)[1:]


def _is(command: str, example: str) -> bool:
    return _words(example)[:len(command.split())] == command.split()


def test_every_command_is_in_the_manual_with_its_options_and_an_example():
    assert problems(MANUAL, _accepted()) == []


@pytest.mark.parametrize("example", [e for _, _, es in reference(MANUAL)[0].values() for e in es])
def test_the_examples_are_commands_the_exe_takes(example):
    words = _words(example)
    if words[0] in commands.names():
        commands.parser(words[0]).parse_args(words[1:])
    elif words[0] in OWN:
        OWN[words[0]]().parse_args(words[1:])
    else:
        M.parser().parse_args(words)


def test_every_mcp_tool_is_in_the_manual_with_its_arguments():
    assert mcp_problems(MANUAL, M_TOOLS()) == []


def test_an_mcp_tool_or_argument_the_manual_leaves_out_is_found():
    tools = [*M_TOOLS(), ("ui_brand_new", "", {"properties": {"x": {}}}),
             ("ui_windows", "", {"properties": {"filter": {}, "fast_mode": {}}})]
    assert mcp_problems(MANUAL, tools) == [
        "ui_brand_new: not in the manual's section MCP TOOLS",
        "ui_brand_new: no `call ui_brand_new` in the COMMAND REFERENCE",
        "ui_windows: argument fast_mode (--fast-mode) is not in the usage of `call ui_windows`"]


def test_a_hidden_option_needs_a_reason():
    c = argparse.ArgumentParser()
    c.add_argument("--secret", help=argparse.SUPPRESS)
    assert hidden_problems({**_accepted(), "brand-new": (c, set())}) == ["brand-new: --secret is hidden from --help and from HIDDEN"]
    assert hidden_problems(_accepted()) == []


def test_a_command_or_option_the_manual_leaves_out_is_found():
    c = argparse.ArgumentParser()
    c.add_argument("--fast")
    said = problems(MANUAL, {**_accepted(), "brand-new": (c, _options(c)), "windows": (c, {"--fast", "--json", "--background"})})
    assert said == ["brand-new: not in the manual's COMMAND REFERENCE", "windows: --fast is not in its usage"]


def test_the_manual_needs_nothing_else():
    """Its reader has the exe and this file only: no pointer into the repo, and its example Scripts are valid."""
    assert not re.findall(r"\]\((?!https?:)[^)#]+\)|\bdocs/|\bworkspace/|uiagent/\w+\.py|AGENTS\.md|README", MANUAL)
    scripts = [json.loads(b) for b in re.findall(r"```json\n(.*?)\n```", MANUAL, re.S) if '"steps"' in b]
    assert len(scripts) >= 2
    for s in scripts:
        SC.check_conditions(SC.normalize(s))


def test_the_manual_opens_with_its_purpose_and_a_table_from_task_to_section():
    title, what, *_ = re.split(r"^## ", MANUAL, flags=re.M)
    assert "accessibility" in title                                     # what uiagent is for, before anything else
    rows = [[c.strip() for c in r.strip("|").split("|")] for r in re.findall(r"^\|.*\|$", what, flags=re.M)][2:]
    headings = re.findall(r"^##+ (.+)$", MANUAL, flags=re.M)
    named = [s for r in rows for s in r[-1].split(", ")]
    assert len(rows) >= 10 and [s for s in named if not any(h.startswith(s) for h in headings)] == []


def test_the_manual_shows_the_lowest_input_policy_by_its_name_of_today():
    """The old name is only said where the manual explains that it still works; `Headless` is another word."""
    said = [x for x in MANUAL.splitlines() if re.search(r"`headless`|--policy headless|policy is headless", x)]
    assert all("old name" in x for x in said) and len(said) == 1


API_FIRST = ("WHAT TO READ", "THE ENGINE", "THE CONTRACT", "API REFERENCE", "MCP TOOLS", "THE COMMAND LINE", "COMMAND REFERENCE")


def order_problems(manual: str) -> list:
    """The parts in the order the manual promises: the API, then the MCP tools, then the command line."""
    headings = re.findall(r"^## (.+)$", manual, flags=re.M)
    at = {p: next((i for i, h in enumerate(headings) if h.startswith(p)), None) for p in API_FIRST}
    out = [f"no section {p}" for p, i in at.items() if i is None]
    found = [i for i in at.values() if i is not None]
    return out + ([f"the sections should come in this order: {', '.join(API_FIRST)}"] if found != sorted(found) else [])


def test_the_manual_puts_the_api_first():
    assert order_problems(MANUAL) == []
    contract = MANUAL.split("\n## THE CONTRACT\n", 1)[1].split("\n## ", 1)[0]
    assert "Invoke-RestMethod" in contract and "urllib" in contract      # the helper the examples call, in both


def test_the_api_reference_is_in_its_form():
    """Each route: `METHOD /api/path` at the margin, what it does, and an example `api METHOD /api/...` of itself; each
    section opens with what its routes are for."""
    assert R.reference_problems(MANUAL) == []


def test_a_manual_out_of_order_is_found():
    parts = ["WHAT TO READ", "THE CONTRACT", "THE ENGINE: FIND", "API REFERENCE", "THE COMMAND LINE", "COMMAND REFERENCE"]
    assert order_problems("".join(f"\n## {p}\n" for p in parts)) == [
        "no section MCP TOOLS", "the sections should come in this order: " + ", ".join(API_FIRST)]
