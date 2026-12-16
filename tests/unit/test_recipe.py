import json

import pytest

from uiagent import recipe as R


class FakeSession:
    """Records calls; elements listed in `missing` make actions fail like the real thing."""

    def __init__(self, missing=(), failing_checks=()):
        self.calls = []
        self.missing = set(missing)
        self.failing = set(failing_checks)

    def attach(self, **kw):
        self.calls.append(("attach", kw))
        return {"pid": 1}

    def launch(self, cmd, window=None, timeout=60):
        self.calls.append(("launch", cmd))
        return {"pid": 1}

    def act(self, do, target, value, **kw):
        if target in self.missing:
            raise LookupError(f"nothing matches {target!r}")
        self.calls.append(("act", do, target, value))
        return {"ok": True, "method": "invoke", "changes": []}

    def expect(self, checks, timeout=5):
        self.calls.append(("expect", [c["target"] for c in checks]))
        ok = not any(c["target"] in self.failing for c in checks)
        return {"ok": ok, "results": ["ok" if ok else "failed"]}


RECIPE = {
    "name": "demo",
    "params": {"name": "Alpha"},
    "app": {"window": "demo"},
    "steps": [
        {"do": "set_value", "target": 'edit[label="Name"]', "value": "${name}",
         "expect": [{"target": "button#add", "state": "enabled"}]},
        {"do": "menu", "value": "File > New"},
        {"do": "click", "target": "button#add"},
        {"do": "wait", "target": 'listitem "${name}"', "timeout": 1},
    ],
}


def test_validate_good_recipe():
    assert R.validate(RECIPE) == []


def test_validate_catches_mistakes():
    bad = {"steps": [{"do": "explode"}, {"do": "click"}, {"do": "set_value", "target": "edit"},
                     {"do": "click", "target": 'button "x" >>'}, {"do": "menu"}]}
    errs = R.validate(bad)
    assert len(errs) == 5
    assert any("unknown 'do'" in e for e in errs)
    assert any("needs a 'target'" in e for e in errs)
    assert any("needs a 'value'" in e for e in errs)
    assert any("bad selector" in e for e in errs)


def test_run_substitutes_params_and_verifies():
    s = FakeSession()
    rep = R.run(RECIPE, s, params={"name": "Beta"})
    assert rep["ok"], R.format_report(rep)
    assert ("act", "set_value", 'edit[label="Name"]', "Beta") in s.calls
    assert ("act", "menu", None, "File > New") in s.calls
    assert ("expect", ['listitem "Beta"']) in s.calls


def test_run_stops_at_first_failure_with_diagnostics():
    s = FakeSession(missing={"button#add"})
    rep = R.run(RECIPE, s)
    assert not rep["ok"] and rep["stopped_at"] == 2
    assert "nothing matches" in rep["steps"][-1]["error"]
    text = R.format_report(rep)
    assert "FAIL" in text and "nothing matches" in text


def test_failed_expectation_fails_the_step():
    s = FakeSession(failing_checks={"button#add"})
    rep = R.run(RECIPE, s)
    assert not rep["ok"] and rep["stopped_at"] == 0


def test_optional_steps_do_not_stop_the_run():
    r = json.loads(json.dumps(RECIPE))
    r["steps"][2]["optional"] = True
    s = FakeSession(missing={"button#add"})
    rep = R.run(r, s)
    assert [st["ok"] for st in rep["steps"]] == [True, True, False, True]
    assert rep["ok"]


def test_missing_param_is_reported():
    r = json.loads(json.dumps(RECIPE))
    r["params"] = {}
    rep = R.run(r, FakeSession())
    assert not rep["ok"] and "missing parameter" in rep["steps"][0]["error"]


def test_save_and_load_roundtrip(tmp_path):
    p = R.save(RECIPE, tmp_path / "r" / "demo.json")
    assert R.load(p) == RECIPE
    assert R.load(json.dumps(RECIPE)) == RECIPE


@pytest.mark.parametrize("path", ["recipes/eclipse_new_java_project.json", "recipes/eclipse_delete_project.json",
                                  "recipes/demo_add_project.json"])
def test_shipped_recipes_are_valid(path):
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    assert R.validate(R.load(root / path)) == []


def test_an_expect_step_without_checks_is_refused_before_anything_runs():
    from uiagent import recipe as R
    errs = R.validate({"steps": [{"do": "click", "target": "button"}, {"do": "expect", "target": "edit", "expect": [{}]}, {"do": "wait"}]})
    assert len(errs) == 2 and "step 1" in errs[0] and "checks" in errs[0] and "target" in errs[1]
