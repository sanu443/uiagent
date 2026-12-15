""""Explore this app first?" answered no, on the real Notepad++ (UIAGENT_BACKGROUND=1 and UIAGENT_BACKGROUND_CHAT=1): a Claude
chat on the hidden desktop makes a Script of the actions it tried, and that draft passes a run with no LLM, from a
freshly started app. Notepad++ has a settings folder of its own (the `npp` fixture)."""
import json

import pytest

from uiagent import background as B

from .test_background import DESKTOP, cli, hidden, pytestmark  # noqa: F401 - hidden: autouse
from .test_mcp_background import chat, npp  # noqa: F401 - npp is a fixture

TASK = ("Make a Script for Notepad++: open a new tab with the menu File > New, type a text (a Parameter named text, default "
        "Hello) into its text area, check that the text area shows it, then close that tab with File > Close and answer No to "
        "saving. Try every step on the live app first, then give me the Script.")


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """An engine with its apps on the hidden desktop, on a data folder of its own."""
    for k, v in {"STUDIO_DIR": "studio", "MODEL_DIR": "models", "DOCS_ROOT": "docs", "LOG": "logs"}.items():
        monkeypatch.setenv("UIAGENT_" + k, str(tmp_path / v))
    monkeypatch.setenv("UIAGENT_STUDIO_PORT", "0")
    monkeypatch.delenv("UIAGENT_STUDIO_URL", raising=False)
    assert json.loads(cli("engine", "start", "--background", "--json"))["desktop"] == DESKTOP
    yield
    cli("engine", "stop", "--force")


@chat
def test_after_no_a_chat_makes_a_script_that_runs_without_an_llm(npp, engine):  # noqa: F811
    cli("app", "add", npp["name"], "--exe", npp["exe"], "--process", npp["process"], "--window", npp["window"])
    [app] = json.loads(cli("app", "list", "--json"))["apps"]
    new = ("chat", "new", app["id"], "--for-script", "--background", "--provider", "claude", "--model", "sonnet", "--json")
    asked = json.loads(cli(*new, ok=2))
    assert "--explore" in asked["answer"] and "--no-explore" in asked["answer"]
    cid = json.loads(cli(*new, "--no-explore"))["chat"]["id"]

    say, used, script = TASK, [], None
    for _ in range(6):
        said = json.loads(cli("chat", "say", app["id"], cid, say, "--json"))
        used += [e.get("name") for e in said["events"] if e.get("type") == "tool"]
        print(said["text"][-1500:], used)
        script = said["script"] or script
        if script:
            break
        cli("author", "use", cid, "--app", app["id"])
        for r in said["approvals"]:
            cli("author", "approve", r["id"])
        say = "Approved, go on." if said["approvals"] else "Yes, go on, and give me the Script."
    assert script and "ui_start" in used and {"ui_act", "ui_batch"} & set(used)
    assert not {"ui_explore", "ui_learn"} & set(used)
    print(cli("script", "show", app["id"], script["id"]))

    cli("background", "close", "--force")                   # what the chat left open: the run starts from nothing
    run = json.loads(cli("script", "test-run", app["id"], script["id"], "--param", "text=No model here", "--real",
                         "--confirm", "--json"))
    assert run["done"]["ok"] and all(s["ok"] for s in run["steps"])
    assert {w["desktop"] for w in B.windows() if w["process"].lower() == "notepad++.exe"} == {DESKTOP}
    assert json.loads(cli("explore", "first", app["id"], "--json")) == {"ok": True, "app_model": False, "answer": "no"}
