"""Run `uiagent <command> ...` in this process against a test's Studio server, as an agent would from a terminal.

    cli = commandline.Cli(studio.base, capsys)
    code, out, err = cli("app", "list")
    code, data = cli.json("app", "list")        # the same with --json, parsed
"""
import json

from uiagent.__main__ import main


class Cli:
    def __init__(self, base, capsys):
        self.base, self.capsys = base, capsys

    def __call__(self, *args):
        self.capsys.readouterr()
        try:
            code = main([*args, *(["--url", self.base] if self.base else [])])
        except SystemExit as e:
            code = e.code
        done = self.capsys.readouterr()
        return code, done.out, done.err

    def json(self, *args):
        code, out, err = self(*args, "--json")
        return code, json.loads(out)
