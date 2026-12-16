# 08: "Explore this app first?"

**What to build:** When work starts on an app with no App Model, uiagent asks whether to explore it first. Yes shows the Exploration plan. No lets the agent drive the app through MCP, check each result in the accessibility tree, and turn what worked into a deterministic Script.

Shared decisions and probe evidence: [spec](../spec.md).

**Blocked by:** 04 (MCP in the background), 05 (Full Script creation from the terminal), 07 (Projects, Exploration and App Model from the terminal)

**Status:** ready-for-agent

- [ ] At a terminal it is a question; with no one to answer, exit 2 names the two flags that answer it
- [ ] An agent using MCP is told the app has no App Model and to ask the user before exploring; it never explores on its own
- [ ] The answer is remembered per app and can be changed
- [ ] With "no", a real Claude chat on Notepad++ produces a Script draft from actions it tried, and the draft passes a run with no LLM
- [ ] An app that already has an App Model is not asked about
