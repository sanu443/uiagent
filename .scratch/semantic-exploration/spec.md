# Spec: semantic Exploration and a progressive-disclosure App Model

Status: ready-for-agent
Date: 2026-12-11

## Problem Statement

I want to tell an agent "create a Java project with a class in it" (later: "set this EXAM test parameter",
"flash this ECU in vFlash") and get back a **deterministic** Flow plus a Parameter file that a script runs with
no LLM. Today the agent doesn't know the app well enough to write that Flow. The GUI map only stores screens,
controls and "action A in screen X opened screen Y". It has no meaning (what a screen is for, which fields are
required, what is dangerous) and no record of which workflows were actually proven to work.

The pass-1 crawler showed the other side of the problem. A blind deterministic crawl takes ~2 minutes for
60 actions on Eclipse. It misses the dialogs that matter (New Java Project, New Class, Preferences),
records "Loading..." as a State, wanders into my own folders through the OS file dialog, and can't tell which
field unblocks Next. Asking an LLM after every click would fix the meaning but would be slow and expensive.

Finally, everything learned has to be readable by a fresh agent without loading all of it. A dump of every
screen of Eclipse would fill the context window and drown the few screens a task needs.

## Solution

Exploration becomes a pipeline that turns docs and clicks into a layered **App Model**. The App Model is stored
as a documentation tree that follows the same progressive-disclosure rules as this repo's AGENTS.md:
**app index → area guide → screen card / capability → structural graph**.

1. **Knowledge seed.** An agent reads any docs I provide (or the app's own help) and writes the app index:
   what the app is for, its areas, its own terms, and candidate goals. Everything is marked `unverified`.
2. **Survey** (no LLM). The crawler reads the menu tree and opens every safe dialog read-only (tabs, tree pages,
   Next, Cancel). It writes the structural graph of States and Transitions.
3. **Describe** (one LLM call per Episode, not per click). An Episode is one dialog chain, from open to dismiss.
   The agent gets each State's controls once plus each step as "action + change", and writes Screen cards. A
   deterministic Required-field probe measures which fields are required.
4. **Goal-directed exploration.** I name a Goal ("project management: create/remove projects, add classes and
   interfaces"). At each new Frontier the agent does one Triage call: it ranks the unexplored items or skips
   them, so irrelevant branches (e.g. the Languages preferences) are never clicked.
5. **Practice.** For each Goal the agent proposes a Capability (a parameterized step list). The runner executes
   it in a resettable Sandbox and checks its postcondition in the tree. Only a passing Capability is saved as
   `verified`.
6. **Authoring.** When I ask for a Flow, the agent composes verified Capabilities. If one is missing, it runs a
   targeted exploration of just that gap and writes the result back, so the next request doesn't explore again.

Every item in the App Model carries a Knowledge status, `unknown → seen → described → verified`, so "what we
know and what we don't" can be read directly.

## User Stories

1. As a user, I want to point Exploration at docs I already have for an app, so that the agent starts from what
   the vendor says instead of rediscovering it by clicking.
2. As a user, I want Exploration to check whether an App Model already exists for the app, so that it continues
   from there instead of starting over.
3. As a user, I want the knowledge seed to list the app's areas, terms and candidate goals, so that I can pick
   goals in the app's own vocabulary.
4. As a user, I want everything from docs to be marked `unverified`, so that nobody mistakes documentation for
   observed behaviour.
5. As a user, I want a Survey that runs with no LLM, so that the bulk of the graph costs nothing.
6. As a user, I want the Survey to open only dialogs that can be dismissed without side effects, so that my app
   state is not changed.
7. As a user, I want a deny list (delete, remove, exit, restart, install, update, run, commit …) that the
   crawler never fires, so that Exploration can't destroy anything.
8. As a user, I want the crawler to skip OS file dialogs and other system dialogs, so that it never browses my
   personal folders.
9. As a user, I want the crawler to stop and report when a dialog won't dismiss, so that one stuck dialog
   doesn't lead to more accidental changes.
10. As a user, I want a budget (actions, depth, time) per run, so that Exploration ends predictably.
11. As a user, I want the crawler to wait until the tree stops changing before recording a State, so that
    transient screens like "Loading..." are not recorded.
12. As a user, I want States identified by window class plus a control fingerprint that ignores unstable
    numeric AutomationIds, so that the same dialog isn't recorded as a new State on every visit.
13. As a user, I want the order of exploration to be menus first, then read-only dialog content, then inputs,
    then Next, so that the cheap and safe information is collected first.
14. As a user, I want the crawler to batch its steps into Episodes and call the agent once per Episode, so
    that Exploration is cheap.
15. As a user, I want the Describe call to receive each State's controls once and every step as action plus
    change, not full trees, so that each call stays short.
16. As a user, I want a Screen card for each described State with its purpose, fields and their meaning,
    constraints, dangerous buttons, how to reach it and its Knowledge status, so that an agent understands a
    screen without opening it.
17. As a user, I want the required fields of a form to be measured by a deterministic Required-field probe, not
    guessed by the LLM, so that the Screen card is correct.
18. As a user, I want the probe to record what each field accepts and what error it shows, so that Flows can
    validate Parameter files before running.
19. As a user, I want to give Exploration a Goal in plain words, so that it explores only the workflows I care
    about.
20. As a user, I want a Triage call at each Frontier that ranks or skips unexplored items against the Goal,
    so that irrelevant branches are pruned before they are clicked.
21. As a user, I want pruned items recorded with the reason and the Goal that pruned them, so that a later
    Goal can revisit them.
22. As a user, I want Practice to run only in a Sandbox that can be reset, so that pressing Finish or OK while
    learning can't damage real work.
23. As a user, I want a Capability to be saved as `verified` only after it passed from a clean Sandbox and its
    postcondition was confirmed in the tree, so that Flows are built only from proven steps.
24. As a user, I want a failing Capability to be retried with the failure's change report given to the agent,
    with a retry limit, so that small mistakes are fixed without me.
25. As a user, I want each Capability to declare its parameters, preconditions, postcondition and the app
    version it was verified on, so that I know when to re-verify it.
26. As a user, I want the App Model laid out as index → area → screen card / capability → graph, so that an
    agent reads only the part its task needs.
27. As a user, I want the app index to stay short and only route (areas, one line each, with the task that
    should open them), so that it is cheap to load every time.
28. As a user, I want each area guide to list its Screens, its Capabilities and its open Frontier, so that an
    agent sees at once what is known and what isn't in that area.
29. As a user, I want each fact to live in one place (the graph holds structure, the screen card holds meaning,
    the capability holds steps), so that pages never contradict each other.
30. As a user, I want screen cards and capabilities to link to each other by name, not to copy each other, so
    that updating one doesn't leave stale copies.
31. As a user, I want the structural graph written only by the crawler, so that agent-written prose never
    corrupts the machine-readable part.
32. As a flow author (agent), I want to ask "is there a verified Capability for this?" and get a direct answer,
    so that I compose instead of exploring.
33. As a flow author (agent), I want a missing Capability to trigger a targeted exploration limited to that
    gap, so that authoring a Flow doesn't need a full re-exploration.
34. As a flow author (agent), I want the result of a targeted exploration written back into the App Model, so
    that the next request finds it.
35. As a user, I want a report at the end of each run (States found, described, pruned, Capabilities verified,
    tokens used, time), so that I can compare exploration strategies.
36. As a user, I want to run the batch-size comparison on Eclipse (one dialog chain per call vs several vs a
    fixed number of actions), so that the Episode size is chosen from measurements.
37. As a user, I want the App Model to contain no pixel positions, so that it can be shared across PCs and
    screen setups.
38. As a user, I want the App Model to live per app and outside the code, so that EXAM and vFlash models can be
    built on PCs that have licenses and copied around.
39. As a user, I want Exploration to keep working when no LLM is configured (Survey and probe only), so that the
    structural part can run on a locked-down corporate PC.
40. As a maintainer, I want the existing GUI map tools to keep working while the App Model grows, so that
    nothing that works today breaks.

## Implementation Decisions

- **Terms** (to be recorded in uiagent's glossary): App Model, State, Transition, Episode, Frontier, Goal,
  Triage, Screen card, Required-field probe, Capability, Sandbox, Knowledge status, Flow, Parameter file.
- **App Model documentation tree** (progressive disclosure, same rules as the repo's AGENTS.md):
  - *App index*: purpose of the app, its areas as a routing table ("open this when the task is …"), glossary
    of the app's terms, open Goals. Routes only; no screen details.
  - *Area guide*: one per area (e.g. Projects, Preferences, Run). Lists its Screen cards, its Capabilities and
    its Frontier with Knowledge status. Split by task branch, not by size.
  - *Screen card*: one per described State. Purpose, fields (meaning, required: measured, accepted values,
    errors), constraints, danger, how to reach it (by name of a Transition path, not copied steps), status.
  - *Capability*: params, preconditions, steps, postcondition, verified_on (app version, date), status.
    Machine-readable, so the deterministic runner and Flows can use it.
  - *Structural graph*: States and Transitions, written only by the crawler.
  Parents route, leaves explain; one fact in one place; links by stable name, never line numbers.
- **Knowledge status** on every State, Frontier item and Capability: `unknown`, `seen`, `described`,
  `verified`, plus `pruned` with reason and Goal.
- **Two LLM call types only**: Triage (input: Goal + Frontier items as one-line labels; output: ranked list and
  skips with reasons) and Describe (input: one Episode; output: Screen cards and area updates). The crawler, the
  probe and the runner are deterministic.
- **The agent is an injected interface** (Triage, Describe, Propose/Fix Capability) so Exploration runs with a
  stub, with any LLM, or with none (Survey only).
- **UIA backend is an injected interface** too. Because of A9 (the native UIA client returns empty trees on
  this PC), the .NET bridge from the prototype becomes a real backend behind the same interface as the
  pywinauto one.
- **Episode boundary** = one dialog chain from open to dismiss, capped by an action budget. Default chosen by
  the Eclipse comparison (story 36).
- **Safety modes**: Survey (no OK/Finish/Apply, Cancel-dismiss, deny list, system-dialog skip list, stop on
  stuck dialog) and Practice (OK/Finish allowed, only with a declared Sandbox and its reset step).
- **Sandbox** is declared per app in its profile: how to start the app on a throwaway location, how to reset
  it. For Eclipse: a scratch workspace.
- The existing GUI map stays as is; the App Model's structural graph supersedes it later, in a separate change.
- The crawler fixes learned in pass 1 (numeric ids ignored, action by supported pattern, settle until stable,
  allow list, extra menu entries, follow Next) carry over from the prototype into the real module.

## Testing Decisions

- A good test drives Exploration from the outside and checks the App Model it produced: which States, Screen
  cards, Capabilities and statuses exist. It never asserts internal crawler order or prompt text.
- **One seam**: the Exploration entry point, given a fake backend and a stub agent. The fake backend serves
  trees built with the existing `fakes` helper and applies scripted Transitions (button X opens dialog Y, field
  Z enables Next). The stub agent returns canned Triage and Describe answers. Tests read the resulting App Model
  tree from a temp folder.
- Unit tests at that seam cover: deny list and system dialogs never fired; stuck dialog stops the run; transient
  State not recorded; same dialog with new numeric ids gives the same State; Required-field probe finds the
  right fields; pruned branch never clicked; Capability verified only on postcondition pass; status
  transitions; budget respected; App Model index stays routing-only (no screen details in it).
- Integration (real app): the Eclipse suite, guarded by an environment variable like the existing
  `test_eclipse.py`: survey + one Goal ("create Java project") ends with a verified Capability in a scratch
  workspace.
- Prior art: `tests/unit/fakes.py` and `test_guimap.py` (map on disk, reload, broken file not fatal),
  `tests/integration/test_eclipse.py`, `test_demo_app.py` (explore without side effects).

## Out of Scope

- Flow and Parameter file format, Drift reports and Repair.
- The local web GUI for other people.
- Testing on EXAM and vFlash (no licenses on this PC).
- Fixing the native UIA client (A9) itself.
- Replacing the GUI map in the MCP tools.
- Screenshot or vision-based exploration.

## Further Notes

- Research basis: AutoDroid (offline exploration, LLM labels later), AutoDroid-V2 (script from an app document),
  MobileGPT (explore once, recall stored action sequences), SkillWeaver (propose, practice, distill, hone skills).
- Prototype evidence: pass 1 on Eclipse, 60 actions / 136 s / 41 States, snapshots ~117 s of it.
- Open decision: whether EXAM and vFlash can have a resettable Sandbox. Without one, Capabilities there can
  only be verified up to the screen before Finish.
- Glossary and an ADR for the semantic App Model should be written before implementation starts.
