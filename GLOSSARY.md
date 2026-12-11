# Glossary

The words uiagent's code, docs and tickets use for Exploration and the App Model. One or two sentences
each; the decisions behind them are in [docs/adr/](docs/adr/).

| Term | Meaning |
|---|---|
| **App Model** | Everything uiagent has learned about one application, stored per app outside the code as a documentation tree: app index → area guide → Screen card / Capability → structural graph. It holds no pixel positions. |
| **State** | One distinct screen of the app: a top-level window identified by its window class plus a fingerprint of its controls (roles and stable names, numeric AutomationIds ignored). Wizard pages and tabs of one window are separate States. |
| **Transition** | A directed edge in the structural graph: an action (menu path, button, tab, tree page, input) taken in one State and what it led to (another State, a new window, no change). |
| **Episode** | The steps one Describe call sees: by default three dialog chains (a chain runs from the moment a dialog opens until it is dismissed), capped by an action budget. `Budget.episodes` changes the boundary (ADR 0001). |
| **Frontier** | The items seen but not yet explored (menu entries, tabs, tree pages, inputs, Next buttons), each with a Knowledge status. |
| **Goal** | A plain-words description of the workflows to learn ("project management: create/remove projects"). It steers Triage and Practice. |
| **Triage** | The LLM call made when new Frontier items appear: given the Goal and the items as one-line labels, it ranks them or skips them with a reason. Skipped items are never clicked. |
| **Describe** | The LLM call made once per Episode: given each State's controls once and every step as "action + change", it writes Screen cards and area updates. |
| **Screen card** | The meaning of one described State: purpose, fields and what they mean, constraints, dangerous buttons, how to reach it (by Transition name) and its Knowledge status. |
| **Required-field probe** | A deterministic check that varies a form's fields one at a time and watches what enables Next/Finish or which error appears, so "required" is measured, never guessed. |
| **Capability** | A parameterized, machine-readable step list for one workflow (params, preconditions, steps, postcondition, `verified_on`). Saved as `verified` only after it passed in a Sandbox. |
| **Practice** | Running a proposed Capability in a Sandbox with OK/Finish allowed, then checking its postcondition in the tree. |
| **Survey** | Exploration with no LLM: reads the menu tree and opens every safe dialog read-only, dismissing with Cancel. Never presses OK/Finish/Apply. |
| **Sandbox** | A throwaway place the app can work in and be reset, declared in the app's profile (Eclipse: a scratch workspace), or a playground Project the user provides. Practice, and any action that changes things, runs only in one; outside it the agent asks the user first. _Avoid_: playground. |
| **Knowledge status** | What we know about an item: `unknown → seen → described → verified`, plus `pruned` (with reason and Goal) and `unverified` (taken from docs, never observed). |
| **Script** | A deterministic automation of one workflow in one app, built from verified Capabilities, that runs with no LLM. Stored as a step list (Capability steps, ADR 0003); its Python is generated from it. Its configurable values are Parameters. Either general (for the app, any Project) or specific to one Project. Can be imported and exported. _Avoid_: Flow (the old name; App Models saved before 2026-12 keep Scripts under `flows/` until Studio moves them to `scripts/`), App Script, Project Script. |
| **Script chat** | A saved conversation with an LLM about one Script (creating it, asking about it, repairing it). A Script can have several; each keeps its full history so it can be resumed later. When it grows long, older turns are condensed into a summary for the model; the user still sees the whole transcript. |
| **Revision** | One saved version of a Script. Every change (the agent's draft, a save by hand, a rollback) adds one; a rollback re-saves an older one as the newest, so nothing is lost. The newest is the current **draft**. |
| **Publish** | Marking one Revision as the one Operators run. Later drafts don't change it until the Author publishes again. |
| **Parameter** | A value of a Script the user can set before a run (text, long text, checkbox, choice, checklist, file/folder path), tied to the app control it fills and the screen that control is on, shown in a form group. The Author decides which values are Parameters; the agent only records them. A choice offers the values Exploration measured for its control when known. The Project path is always one. |
| **Project** | A document or workspace the app opens (a vFlash project, an Eclipse workspace), registered in Studio with its path next to the app's. What it contains (block names, files) differs per Project; the App Model describes the app itself. |
| **Project profile** | What was learned about one Project (its items, names, last paths). A cache: Scripts read live values again before acting. |
| **Author** | A person who builds Scripts: chats with the agent, runs Explorations, edits code. |
| **Operator** | A person who only runs Scripts: picks one, sets its Parameters, presses Run; never sees chats or code. _Avoid_: end user. |
| **Parameter file** | A named set of values a Script runs with; a Script has several, one of them the default. An Author's sets ship with the Script; an Operator's stay on their PC and survive new versions and re-imports. Values changed for one run are not saved. Validated before a run (required, valid choice, path and checklist items exist), using what the Required-field probe measured. |
| **Backend** | The injected UIA access layer Exploration uses: pywinauto (native UIA client) or the .NET bridge (managed client, the A9 workaround). |
| **Agent** | The injected LLM interface Exploration uses: Seed, Triage, Describe, Propose/Fix Capability. Absent → Survey only. |
