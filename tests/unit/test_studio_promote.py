"""Making a Project Script general, through the Studio HTTP API with the fake provider.

Ticket 17: in a Script chat the user asks to make a Project Script general; the agent proposes which project-specific
values become Parameters and asks; only its next Script (after the user's OK, with "scope": "general") moves the
Script to the general Scripts, with the new Parameters.
"""
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import answer
from .test_studio_params import WIZ
from .test_studio_projects import setup, studio  # noqa: F401 - fixture

# Written for the Project alpha: the project name "AlphaApp" is typed as it is.
FOR_ALPHA = {
    "title": "Create the AlphaApp project", "group": "Projects",
    "steps": [{"do": "menu", "value": "File > New Project..."},
              {"do": "wait", "target": WIZ},
              {"do": "set_value", "target": f'{WIZ} >> edit[label="Name"]', "value": "AlphaApp"},
              {"do": "click", "target": f'{WIZ} >> button "Finish"'},
              {"do": "wait", "target": WIZ, "state": "gone"}],
}
PROPOSAL = ("To make it general I would turn one project-specific value into a Parameter: the project name "
            "\"AlphaApp\" becomes `name` (text, default empty). The Project path stays a Parameter. Shall I?")


def test_after_approval_a_project_script_is_general_with_the_new_parameters(studio, dirs):  # noqa: F811
    a, alpha, beta = setup(studio, dirs)
    studio.fake.turns = [answer(FOR_ALPHA)]
    chat = studio("POST", f"/api/apps/{a['id']}/chats", {"project": alpha["id"]})[1]
    [made] = [e for e in studio.say(a["id"], chat["id"], "Create the AlphaApp project") if e["type"] == "script"]
    sid, url = made["id"], f"/api/apps/{a['id']}/scripts/{made['id']}"
    assert studio("GET", url)[1]["script"]["project"] == alpha["id"]

    # the user asks; the agent only proposes and asks: nothing changes yet
    later = studio("POST", f"/api/apps/{a['id']}/chats", {"script": sid})[1]
    studio.fake.turns = [PROPOSAL]
    evs = studio.say(a["id"], later["id"], "Make this Script general so it works on any project")
    assert not [e for e in evs if e["type"].startswith("script")]
    assert '"scope": "project"' in studio.fake.chat_convs[-1].sent[0]          # the agent saw the Script's scope
    assert "general" in studio.fake.chat_convs[-1].system                      # and the brief says how to promote
    still = studio("GET", url)[1]
    assert (still["script"]["project"], still["revision"]) == (alpha["id"], 1)

    # the user approves; the agent's next Script says "scope": "general" and carries the new Parameter
    general = dict(FOR_ALPHA, title="Create a project", scope="general",
                   params=[{"name": "name", "label": "Project name", "kind": "text", "default": ""}],
                   steps=[dict(s, value="${name}") if s.get("value") == "AlphaApp" else s for s in FOR_ALPHA["steps"]])
    studio.fake.turns = [answer(general, "Done.")]
    [rev] = [e for e in studio.say(a["id"], later["id"], "Yes, do it") if e["type"] == "script"]
    assert rev["revision"] == 2 and rev["created"] is False

    got = studio("GET", url)[1]["script"]
    assert got["scope"] == "general" and "project" not in got
    params = {p["name"]: p for p in got["params"]}
    assert set(params) == {"name", "project_path"} and params["project_path"]["project"] is True
    assert params["project_path"]["default"] == ""                              # chosen per run, not alpha's
    listed = {s["id"]: s for s in studio("GET", f"/api/apps/{a['id']}/scripts")[1]["scripts"]}
    assert listed[sid]["project"] is None and listed[sid]["scope"] == "general"
    assert studio("GET", f"/api/apps/{a['id']}/projects/{alpha['id']}")[1]["scripts"] == []
    # "Run on this Project" now fills the path of any Project
    assert studio("GET", f"{url}/form?project={beta['id']}")[1]["values"]["project_path"] == beta["path"]
