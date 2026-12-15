# Roadmap

What uiagent is for, and the order in which it gets there. Agreed with the user on 2026-12-15. One
direction at a time: the next starts only when the one before it is done.

| # | Direction | State | Where |
|---|---|---|---|
| 1 | **Agent-authored Scripts.** The user talks to an agent in a Script chat. The agent uses the MCP tools to look at the app, writes a step-list Script, and tests it in a Sandbox until it passes. The user gets a Script that runs with no LLM. Proved end to end on Eclipse and Excel, with no browser, so that no technique is Eclipse-only | in progress | [spec](../.scratch/agent-authored-scripts/spec.md) |
| 2 | **Demonstrations.** The user names a task and does it by hand. uiagent records the steps live from UIA events and tree changes (typed text included). The agent turns the recording into a Script draft (values that change become Parameters) and adds new screens to the App Model. The draft must pass a Test run before Publish. Unlike UFO², the recording becomes a replayable Script, not a hint in a prompt | not started; starts after 1 | proposal: `../../ufo-eval/docs/ufo-overview.md` ("What it would take in uiagent") |
| 3 | **App knowledge in conversations.** Agents keep per-app knowledge (the App Model: screens, Capabilities, notes) in the background of long chats about an app, so each new Script starts from what is already known | partly built (App Model, knowledge writers); no work planned until 2 | [app-model.md](app-model.md) |

Apps: Eclipse and Excel are the test targets. vFlash is the real target, but no agent can test on it (it
needs a licence). Its readiness is predicted from what worked on both test apps (see
[limitations.md](limitations.md)).

Not on the roadmap: any app's COM or scripting API in place of UIA. Microsoft UFO² was evaluated and is
not used to run Scripts: `../../ufo-eval/docs/findings.md`; its ideas may be borrowed (ticket 04 of the spec).
Power Automate Desktop was ruled out on 2026-12-15 (ASSUMPTIONS A1).
