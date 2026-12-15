# 04: What UFO² does better, and what uiagent borrows

**What to build:** One research write-up in the UFO evaluation folder that answers "would a common solution be better?" with evidence and turns it into a list of ideas for uiagent. For each thing UFO² does better (request decomposition, multi-app planning, the vision fallback for controls UIA misses, saving what worked after a run, app APIs through MCP, the evaluation agent, the safety guard), it records: uiagent's limit today, how UFO solves it (with the module, from the existing code map), and borrow / don't borrow, with a cost. It builds on the existing findings, overview and code map instead of repeating them. Power Automate Desktop is already ruled out (ASSUMPTIONS A1) and is not part of this.

**Blocked by:** None (can start immediately)

**Status:** done (2026-12-15)

- [x] Every idea in the list has limit / how UFO does it / verdict / cost
- [x] Ideas marked "borrow" are added to uiagent's roadmap (or a follow-up spec) in the right direction, not implemented here
- [x] The UFO evaluation folder's map lists the new file

## Comments

2026-12-15: `ufo-eval/docs/ufo-vs-uiagent-ideas.md`. Eight ideas (the seven named plus demonstrations), each with uiagent's limit, UFO's module, verdict and cost. Borrowed: sub-tasks as Script structure (direction 1), checking the Script against what was agreed before Publish (1), saving what worked into the App Model on Publish (3), the task-description pairing of demonstrations (2). Not borrowed: vision fallback (breaks headless and determinism, needs a GPU model), multi-app planning (not needed yet), app APIs through MCP (out of scope; the shape to use if vFlash's DLL API is ever wanted), UFO's prompt-only safety guard (uiagent's gate is stronger). Listed in uiagent's `docs/roadmap.md`, "Ideas borrowed from UFO²". ufo-eval's map lists the file.
