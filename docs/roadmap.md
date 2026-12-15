# Roadmap

What uiagent is for, and the order in which it gets there. Agreed with the user on 2026-12-15. One
direction at a time: the next starts only when the one before it is done.

| # | Direction | State | Where |
|---|---|---|---|
| 1 | **Agent-authored Scripts.** The user talks to an agent in a Script chat. The agent uses the MCP tools to look at the app, writes a step-list Script, and tests it in a Sandbox until it passes. The user gets a Script that runs with no LLM. Proved end to end on Eclipse and Excel, with no browser, so that no technique is Eclipse-only | in progress: Eclipse done; Excel Script published (its integration test still to run); the generality report and vFlash prediction (ticket 08) not started | [spec](../.scratch/agent-authored-scripts/spec.md); tickets in `issues/` next to it; reports [eclipse-06](../.scratch/agent-authored-scripts/runs/eclipse-06.md), [excel-07](../.scratch/agent-authored-scripts/runs/excel-07.md); state and decisions on 2026-12-15 (provider at home, Copilot findings, Bitdefender): [progress-2026-12-15](../.scratch/agent-authored-scripts/progress-2026-12-15.md) |
| 2 | **Demonstrations.** The user names a task and does it by hand. uiagent records the steps live from UIA events and tree changes (typed text included). The agent turns the recording into a Script draft (values that change become Parameters) and adds new screens to the App Model. The draft must pass a Test run before Publish. Unlike UFO², the recording becomes a replayable Script, not a hint in a prompt | not started; starts after 1 | proposal: `../../ufo-eval/docs/ufo-overview.md` ("What it would take in uiagent") |
| 3 | **App knowledge in conversations.** Agents keep per-app knowledge (the App Model: screens, Capabilities, notes) in the background of long chats about an app, so each new Script starts from what is already known | partly built (App Model, knowledge writers); no work planned until 2 | [app-model.md](app-model.md) |

Apps: Eclipse and Excel are the test targets. vFlash is the real target, but no agent can test on it (it
needs a licence). Its readiness is predicted from what worked on both test apps (see
[limitations.md](limitations.md)).

## Ideas borrowed from UFO²

From `../../ufo-eval/docs/ufo-vs-uiagent-ideas.md` (2026-12-15), which says why each is borrowed, how UFO does it
and what was not taken (vision fallback, multi-app planning, app APIs, a prompt-only safety guard). Not built yet;
each belongs to a direction above:

| Idea | Direction | What it means in uiagent | Cost |
|---|---|---|---|
| Sub-tasks | 1 | Steps carry an optional `part` name, each part ending with an `expect`; the agent proposes the task as named parts and Studio reports a failure by part | small |
| Check the Script against what was agreed | 1 | Before Publish, one LLM call compares the chat's agreed task with the Script's steps and postcondition and lists what is missing; a warning, never a block. Runs stay judged by the tree | small |
| Save what worked | 3 | Publishing a Script after a passing Test run writes it into the App Model as a verified Capability (plus Screen cards), so the next chat on the app starts from it | medium |
| Read less per snapshot | 1 | UFO reads a window as one flat, filtered request: only enabled, on-screen controls of useful types, 3 properties each, at most 500. A uiagent snapshot of Excel is about 1,300 elements with 34 properties each, 2–4 s a step. Proposal: a filtered skeleton snapshot, grid cells read on demand, `expect`/`wait` reading only the elements they name, dialogs read alone, the ribbon cached per tab. Benchmark first. Details: [progress-2026-12-15](../.scratch/agent-authored-scripts/progress-2026-12-15.md) ("Idea for a next ticket") | medium |
| Task description ↔ what the user did | 2 | The pairing UFO keeps from a demonstration; uiagent records live UIA events instead and makes a replayable Script draft (already the plan of direction 2) | large |

Not on the roadmap: any app's COM or scripting API in place of UIA. Microsoft UFO² was evaluated and is
not used to run Scripts: `../../ufo-eval/docs/findings.md`; the ideas worth borrowing are listed above.
Power Automate Desktop was ruled out on 2026-12-15 (ASSUMPTIONS A1).
