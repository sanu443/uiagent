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
| **Sandbox** | A throwaway place the app can work in and be reset, declared in the app's profile (Eclipse: a scratch workspace). Practice runs only in one. |
| **Knowledge status** | What we know about an item: `unknown → seen → described → verified`, plus `pruned` (with reason and Goal) and `unverified` (taken from docs, never observed). |
| **Flow** | A deterministic script composed of verified Capabilities that runs with no LLM. Its format is out of scope for now. |
| **Parameter file** | The values a Flow runs with (project name, test parameter …), validated against what the Required-field probe measured. |
| **Backend** | The injected UIA access layer Exploration uses: pywinauto (native UIA client) or the .NET bridge (managed client, the A9 workaround). |
| **Agent** | The injected LLM interface Exploration uses: Seed, Triage, Describe, Propose/Fix Capability. Absent → Survey only. |
