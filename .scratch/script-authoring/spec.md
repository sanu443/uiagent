# Spec: Script authoring and running in Studio

Status: ready-for-agent
Date: 2026-12-11 (from a grilling session with Mihai). Terms: [GLOSSARY.md](../../GLOSSARY.md).
Decisions: [ADR 0002](../../docs/adr/0002-studio-local-pwa-over-cli-providers.md) (shell, CLI providers),
[ADR 0003](../../docs/adr/0003-script-is-a-step-list.md) (a Script is a step list).

## Problem Statement

I want to automate workflows in desktop apps (Eclipse, vFlash, …) without writing code and without an LLM in
the loop at run time. Exploration can now build an App Model of an app, but there is no usable way to turn
that knowledge into something I can run. Studio has a first attempt (a chat, "Save as Flow", a flat list of
string values, chats lost with the browser storage), and it doesn't fit how I work:

- I can't pick an app that was never explored and have Studio learn what it is first.
- I describe a workflow in plain words and expect the agent to know the obvious steps already; today it
  greps files and asks me to fill gaps.
- The result is Python I can't read, and the values I want to change (text to type, boxes to tick, paths)
  are untyped strings disconnected from the app's controls.
- My conversations disappear, so I can't come back to a Script a week later and continue.
- Scripts can't be shared with colleagues who only want to run them, and knowledge can't be shared either.
- Some Scripts belong to one Project (a vFlash project, an Eclipse workspace), others to the app in general;
  Studio has no notion of a Project.

## Solution

Studio becomes a desktop app that looks like a ChatGPT-style chat app, with a sidebar listing **Scripts**
(general to the app) and **Projects** (each with its own Scripts). It stays a local Python server shown in an
Edge app window (ADR 0002) and saves everything to disk.

- **Adding an app**: name + path. If it was never explored, the agent researches it on the web and runs a
  Survey, so we share a basic understanding before the first chat. Deeper Exploration happens on demand,
  general or focused on an area, and the agent explores by itself during a Script chat when it lacks
  knowledge, with safety rails on real Projects.
- **Projects**: imported with their path; a read-only Project Exploration learns what's inside.
- **Creating a Script**: "New script" opens a chat. I describe the workflow; the agent writes a Script as a
  step list (no LLM at run time) and records as Parameters exactly the values I said should change. I see
  plain-language steps, never code unless I ask.
- **Running**: a form with my Parameters (typed: text, checkbox, choice from the values the app allows,
  checklist read from the Project, path), named sets of values, a preview and confirmation, then a step
  progress. Failures can be repaired with the agent.
- **Sharing**: Scripts and whole App Models export to files and import elsewhere; an exported Script runs on
  its own.

**UI principle: nothing on screen unless asked for.** Each view shows the minimum needed for its main action.
Details (code, step results, run logs, Knowledge status, counts, token estimates, sources, chat tool calls)
stay behind an explicit click and collapse again. No dashboards, badges or counters by default.

## User Stories

### Apps and knowledge

1. As an Author, I want to add an app by giving its name and executable path, so that Studio can automate it.
2. As an Author, I want Studio to research a newly added app on the web automatically, so that the agent and I share a basic understanding of what it's for before we chat.
3. As an Author, I want the web research stored as a progressive-disclosure tree (an index, topic summaries, source notes with URL and date), so that the agent reads only the summary it needs instead of every article.
4. As an Author, I want facts from the web marked unverified until Exploration confirms them, so that I know which knowledge was observed.
5. As an Author, I want a Survey to run after the web research, so that the agent knows the app's menus and dialogs without me starting anything.
6. As an Author, I want to see only a single line of progress while research and Survey run, so that the screen stays quiet; the full report opens only if I click it.
7. As an Author, I want to start a general Exploration of the whole app, so that the App Model covers everything when I need it.
8. As an Author, I want a general Exploration to show its estimated time and cost and wait for my OK, so that I don't spend hours and tokens by accident.
9. As an Author, I want to start a focused Exploration by describing the area in a chat ("project workflow, not debugger settings"), so that only what I care about is explored.
10. As an Author, I want the agent to turn my description into a Goal and a list of areas to skip and show it to me before starting, so that I can correct it.
11. As an Author, I want the agent to explore by itself during a Script chat when the App Model lacks something, so that I am not asked to run Explorations by hand.
12. As an Author, I want the agent never to press anything that changes state (OK, Finish, Apply, Save, Delete, Flash) on a real Project without asking me, so that exploring can't damage my work.
13. As an Author, I want to provide a playground Project where the agent may act freely, so that it can try workflows end to end safely.
14. As an Author, I want what the agent learns written into the App Model in the same structure as Exploration's output, so that the knowledge stays consistent and navigable.
15. As an Author, I want to export a whole App Model to a file, so that colleagues don't have to explore the app again.
16. As an Author, I want to import an App Model and have it merged with mine, keeping the better-known version of each item, so that imports never downgrade what I verified.
17. As an Author, I want exports to record the app's version, so that I know which version the knowledge was learned on.

### Projects

18. As an Author, I want to import a Project by giving its path under an app, so that I can write Scripts for it.
19. As an Author, I want Studio to explore a newly imported Project read-only, so that the agent knows its items (data blocks, files, names).
20. As an Author, I want the Project's knowledge kept separate from the app's, so that what differs per Project doesn't pollute the App Model.
21. As an Author, I want Projects listed in the sidebar below Scripts, so that I can find Project work quickly.
22. As an Author, I want a Project to show its own Scripts and the general Scripts I already ran on it, so that the list stays short.
23. As an Author, I want "Run on this Project" on any general Script, so that I can use it on a Project without listing it everywhere.

### Creating Scripts

24. As an Author, I want to create a general Script from the Scripts section, so that it can run on any Project of the app.
25. As an Author, I want to create a Project-specific Script by clicking a Project and adding one there, so that it belongs to that Project.
26. As an Author, I want "New script" to open a chat immediately, so that I start by describing what I want.
27. As an Author, I want to describe a workflow in plain words without spelling out obvious steps, so that the agent fills them from the App Model.
28. As an Author, I want the agent to ask me only what it can't learn from the App Model or the app, so that the conversation stays short.
29. As an Author, I want the agent to propose the Script's title, so that I don't have to name it up front.
30. As an Author, I want the Script to appear as soon as the agent has a first draft, so that I can see progress.
31. As an Author, I want every change the agent makes saved automatically as a draft revision, so that I never lose work.
32. As an Author, I want to compare a draft with earlier revisions and roll back, so that I can undo a bad change.
33. As an Author, I want to Publish a version explicitly, so that Operators only see Scripts I consider ready.
34. As an Author, I want to see the Script as plain-language steps ("Type {name} into Name"), so that I understand it without reading code.
35. As an Author, I want the code only behind "Show code", so that it never clutters the screen.
36. As an Author, I want to change a Script by asking in a chat, so that the agent keeps waits and checks consistent.
37. As an Author, I want to ask the agent to make a Project-specific Script general, with it asking me before turning project names into Parameters, so that I can reuse it.
38. As an Author, I want a Test run in a playground Project when one exists, and a warning before a Test run on a real Project, so that testing is safe.
39. As an Author, I want a failed Test run sent back into the chat automatically, so that the agent can fix it without me copying errors.

### Script chats

40. As an Author, I want several chats per Script (creating it, asking about it, repairing it), so that topics don't mix.
41. As an Author, I want chats saved on disk with their full history, so that I can resume one a week later and the provider gets the whole conversation.
42. As an Author, I want long chats to keep working by condensing older turns for the model while I still see the full transcript, so that I never have to start over.
43. As an Author, I want to choose the provider and model per chat, so that I can use Copilot or Claude.
44. As an Author, I want the agent's tool calls collapsed by default, so that the chat reads like a conversation; I expand them when I care.

### Parameters

45. As an Author, I want the values I said should change to become Parameters, and nothing else, so that the form contains exactly what I asked for.
46. As an Author, I want to add a Parameter later by asking in a chat, so that a Script can grow.
47. As an Author, I want Parameters typed (text, long text, checkbox, choice, checklist, file/folder path), so that the form shows the right control.
48. As an Operator, I want choice Parameters to offer the values the app accepts, so that I pick instead of type and can't enter an invalid value.
49. As an Operator, I want checklist Parameters (like data blocks) read from the Project when the form opens, so that I tick what really exists.
50. As an Operator, I want the form grouped and laid out sensibly (decided by the agent), so that it's easy to fill.
51. As an Operator, I want the Project path to be a Parameter, so that a general Script runs on the Project I choose.
52. As an Operator, I want Run disabled until required values are filled, choices are valid, paths exist and checklist items exist, so that I don't start a run that will fail on bad input.
53. As an Operator, I want to choose among named sets of values, so that I can switch between setups ("ECU A", "nightly") quickly.
54. As an Operator, I want to change values for one run without saving them, so that one-off runs don't create clutter.
55. As an Operator, I want to save my own named sets on my PC that survive new versions of the Script, so that my setups aren't overwritten.

### Running

56. As an Operator, I want to run published Scripts from a Run view without chats or code, so that I only see what I need.
57. As an Operator, I want Studio to start the app if it isn't running, so that I don't have to.
58. As an Operator, I want Studio to ask before taking over an app that has another Project open, then open the right Project inside it, restarting only as a fallback with a warning about unsaved work, so that I don't lose work.
59. As an Operator, I want a plain-language preview of the steps with my values filled in when I press Run, so that I know exactly what will be typed and ticked.
60. As an Operator, I want to confirm before steps the App Model marks dangerous, so that a flash or delete never happens by surprise.
61. As an Operator, I want a single progress line while a Script runs, with per-step detail only if I open it, so that the screen stays clean.
62. As an Operator, I want a failed run to stop at the failing step and show what was expected and what was found when I open it, so that I can report or fix it.
63. As an Author, I want "Repair with agent" on a failed run, opening a Script chat with the failure, so that fixing starts with full context.
64. As an Operator without the App Model, I want "Repair" to tell me the App Model is needed, so that I know why I can't repair.
65. As an Author, I want a repaired Script to stay draft until a run passes, so that broken fixes don't reach Operators.
66. As an Operator, I want past runs kept on my PC (when, values, result, failure point), shown only when I open Runs, so that I can check what happened.
67. As an Operator, I want "Run again with these values" on a past run, so that I can repeat it in one click.

### Import and export

68. As an Author, I want to export a Script to one file, so that I can send it to a colleague.
69. As an Author, I want the export to include the Script's Parameter files, and its chats only if I ask, so that private conversations don't leak.
70. As an Operator, I want an imported Script to run with that file alone, without an App Model or an LLM, so that I don't need anything else.
71. As an Operator, I want importing a Script for an app I haven't added to ask for the app's path (and the Project's, if it's Project-specific), so that it's ready to run.
72. As an Operator, I want a Script imported for a different app version marked "not verified on this version" until a run passes, so that I'm careful the first time.

## Implementation Decisions

### UI

- Minimal by default. Sidebar: app switcher, New script, **Scripts**, **Projects** (expandable), chats of the
  open Script are not listed in the sidebar, sign-in/Settings at the bottom. No counts or status badges.
- Script page: opens on the plain-language steps for an Author and on the Parameter form for an Operator.
  Other sections (Parameters, Chats, Runs, revisions, code) are reached by an explicit control and show nothing
  until chosen.
- Progress for long jobs (web research, Survey, Exploration, runs) is one line; the report opens on click.
- The preview and dangerous-step confirmation appear only in the Run confirmation, not on the page.
- The current App Model view (counts, Knowledge status bar) moves behind a "Details" action.
- Run view for Operators: same app, published Scripts only, no chats/code/Exploration controls.

### Modules

- **Script store** (deep module behind Studio): Scripts as step lists with revisions, publish pointer,
  general vs Project scope, Parameters (kind, label, default, options, target control, screen, layout group),
  Parameter files (Author sets shipped with the Script; Operator sets kept per PC, never overwritten by
  import), run history per PC. Interface: create, revise (new draft revision), list revisions, roll back,
  publish, promote to general, export, import.
- **Script runtime**: executes a step list with values on a Backend, reusing the Capability step schema and
  the Practice Runner (steps `{do, ...}`, waits, checks, postcondition). Emits step events (ok/fail, expected
  vs found). Python generation for export/"Show code" calls this runtime, so a generated script and a Studio
  run behave identically (ADR 0003). The existing Flow helpers become the generator's output, not an
  authoring format.
- **Run controller**: start-or-attach the app from its path, detect the open Project, open the target
  Project through the App Model's open-Project Capability (restart fallback after confirmation), resolve
  dynamic choices/checklists read-only before the form, validate values, confirm dangerous steps, record the run.
- **Chat store**: Script chats on disk per Script with full transcript, provider, model, tools; a condensed
  summary of older turns saved alongside when the context limit is near; resuming sends summary + recent turns.
  Replaces browser localStorage. Large tool outputs are truncated when re-sent.
- **Knowledge writer tools** (new uiagent MCP tools): the agent writes Screen cards, Capabilities, online
  doc pages and Project profile entries as structured entries; the App Model regenerates its Markdown tree.
  The agent still has no general file write access.
- **Online research**: on adding an unexplored app, the provider CLI's web search fills an `online` subtree
  in the App Model: index → topic pages → source notes (URL, date, facts), all `unverified`, linked from the
  app index.
- **Project registry and Project Exploration**: Projects (name, path) per app; a read-only Exploration of
  the Project's contents writes a Project profile (cache; runs always read live values).
- **Exploration triggers in Studio**: wire the Explore stub to `explore()` in a background job (general with
  estimate + OK; focused from a chat with Goal + skip list + OK). Autonomous in-chat exploration uses the
  existing safety rails; state-changing actions run only in a Sandbox (playground Project) or after the user
  approves each one. Script chats get the act tools by default.
- **Exchange formats**: Script export = one zip (step list, manifest with app + version + scope +
  Parameters + Capabilities used, Author Parameter files, chats only on request). App Model export = one zip;
  import merges with "higher Knowledge status wins". Exact formats are free (internal); only importability matters.
- **HTTP API**: new routes for apps/Projects, Scripts (CRUD, revisions, publish, promote, export/import),
  Parameter files, runs (start with values, SSE step events, history), chats (persisted), Exploration jobs.
  Same guards as today (127.0.0.1, Host check, `X-Studio: 1`).
- **Agent brief**: the system prompt tells the agent to read the App Model by progressive disclosure, write
  Scripts as step lists from verified Capabilities and the App Model's selectors, make Parameters only of
  values the user named, write the plain-language step text and form layout, and explore by itself within the
  safety rails.

### Vocabulary

- "Script" everywhere in UI, docs and new code. The code's `flow` naming is renamed as part of this work.

## Testing Decisions

- Good tests drive the feature from outside and assert on what a user would observe (API responses, files an
  export produces, step events, what the app fake ended up with), never on internal structures.
- **Seam 1 (main): the Studio HTTP API**, on a free port as `test_studio.py` does today, with three fakes
  injected: the scripted fake app behind the Backend (`fakeapp.py`), a fake provider conversation replaying
  canned agent turns (like the recorded CLI lines in today's provider tests), and a fake web search. Covers:
  add app → research + Survey job, Projects, New script → draft from canned agent output, revisions/publish,
  Parameter validation and dynamic options, run with values → step events and fake-app end state, failure →
  repair chat seeded with the failure, chat persistence and resume (what is sent to the provider), export →
  import round trip, App Model merge.
- **Seam 2 (existing): `explore()`** with `fakeapp.py` and `stubagent.py`, as the `test_explore_*.py` tests do,
  for the knowledge writer tools, focused Goals, Project Exploration and the safety rails (no state-changing
  action outside a Sandbox).
- Integration (by hand / opt-in, as `test_explore_eclipse.py`): one real Eclipse Script authored, run and
  exported end to end.
- Prior art: `tests/unit/test_studio.py`, `tests/unit/test_explore_*.py`, `tests/unit/fakeapp.py`,
  `tests/unit/stubagent.py`.

## Out of Scope

- AI steps (an LLM handling a bounded step at run time when Projects differ) and freezing their results into
  deterministic steps.
- De-duplicating overlapping Explorations; exporting single Exploration slices.
- Direct editing of steps in the step view; a per-Parameter lock toggle.
- Multi-user sync or a server; everything is local files plus import/export.

## Further Notes

- Exploration is implemented but not tested end to end; this spec stands on it. Validate Exploration on
  Eclipse first.
- Capability steps (`{do, ...}`) are the starting point for the Script step list, so Scripts compose verified
  Capabilities naturally.
- The CLIs' stream formats are a moving dependency (ADR 0002).
