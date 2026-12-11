# 0001: A semantic App Model built by Exploration, stored as a progressive-disclosure doc tree

Status: accepted, 2026-12-11. Source spec: `.scratch/semantic-exploration/spec.md`.

## Context

The GUI map (`uiagent/guimap.py`) stores screens, controls and "action A in screen X opened screen Y". It
has no meaning (what a screen is for, which fields are required, what is dangerous) and no record of which
workflows were proven. The exploration prototype (`prototype/explore/`) showed that a blind deterministic
crawl misses the dialogs that matter and can't tell which field unblocks Next, while asking an LLM after
every click is slow and expensive. Whatever is learned must be readable by a fresh agent without loading
all of it. On this PC the native UIA client returns empty trees (ASSUMPTIONS A9).

## Decision

1. **Layout.** The App Model of an app is a folder (per app, outside the code) laid out as
   **app index → area guide → Screen card / Capability → structural graph**. Parents route, leaves explain.
   The index holds the app's purpose, areas (one line each with the task that should open them), the
   app's terms and Goals; never screen details.
2. **One fact in one place.** The structural graph holds structure (States, Transitions, Frontier,
   measured fields). Screen cards hold meaning. Capabilities hold steps. Pages link to each other by
   stable name, never by copying or by line number. The Markdown pages are rendered from these stores.
3. **The graph is written only by the crawler** (and the deterministic probe). Agent prose never enters it.
4. **Exactly two LLM call types during exploration**: Triage and Describe, plus Seed (docs → index) and
   Propose/Fix Capability for Practice. All of them sit behind one injected **Agent** interface, so
   Exploration runs with a stub, with any LLM, or with none (Survey only).
5. **Injected UIA Backend.** Because of A9, the .NET bridge (managed UIA client) becomes a real backend
   behind the same interface as the pywinauto one.
6. **Two safety modes.** *Survey*: no OK/Finish/Apply, dismiss with Cancel, a deny list, a system-dialog
   skip list, stop on a dialog that won't close. *Practice*: OK/Finish allowed, only with a declared,
   resettable Sandbox.
7. **Knowledge status** on every State, Frontier item and Capability: `unknown`, `seen`, `described`,
   `verified`, plus `pruned` (reason, Goal) and `unverified` (from docs).
8. **Episode boundary**: one dialog chain from open to dismiss, capped by an action budget. The default
   may change after the Eclipse comparison (ticket 14).
9. **The existing GUI map stays untouched.** The App Model's graph may supersede it later, in a separate
   change. MCP tools for the App Model are added next to the GUI map tools.

## Consequences

- Exploration is testable at one seam: the entry point with a fake backend and a stub agent; tests read
  the App Model from a temp folder.
- The bulk of the graph costs no tokens; LLM calls scale with Episodes and Frontiers, not clicks.
- A fresh agent reads the short index, then only the area and cards its task needs.
- Two stores of screens exist for a while (GUI map and App Model graph).
- **Open:** whether EXAM and vFlash can have a resettable Sandbox. Without one, their Capabilities can
  only be verified up to the screen before Finish.

## Agent transport (ticket 12)

The real Agent talks to a model through a small transport: stdlib HTTP to the Anthropic Messages API when
`ANTHROPIC_API_KEY` is set, otherwise the local `claude` CLI (`claude -p --output-format json`). No new
Python packages. Selected with `UIAGENT_AGENT` (`http`, `cli`, `auto`, `none`); see
[docs/app-model/agent.md](../app-model/agent.md).

- Raw HTTP, not the `anthropic` SDK: corporate PCs block package installs, and the project's only
  dependency is pywinauto. The request is small (one user message, no tools, no streaming), so urllib is enough.
- The CLI as the second transport: on a PC with no API key but a logged-in `claude`, Exploration still
  works, on the user's existing login. It costs more tokens per call (the CLI's own system prompt, cached).
- JSON in the reply text, checked by the `check_*` validators, not the API's structured-output schema: the
  answers have keys that depend on the run (State ids, item ids), and both transports need the same parsing.
  One retry with the validation error; then `AgentError`, reported, nothing written.
- Default model `claude-opus-5-5`, overridable with `UIAGENT_MODEL`; effort only when `UIAGENT_EFFORT` is set.

## Episode size (ticket 14)

Default: **`chains`**, three dialog chains per Describe call (`Budget(episodes="chains", episode_chains=3)`),
still cut at `episode_actions` (25). Measured on Eclipse on 2026-12-11: the same 40-action Survey, the real
agent through the `claude` CLI, each run on a fresh Sandbox restart
(`.scratch/semantic-exploration/runs/2026-12-11-ticket14-episode-batching.json`):

| Batching | Describe calls | States described | Tokens | Tokens / card | Fields / card | Purpose (chars) | Areas |
|---|---|---|---|---|---|---|---|
| `chain` (one dialog chain per call) | 29 | 29 | 177k | 6.1k | 3.3 | 135 | 17 |
| `chains` (3 chains per call) | 12 | 33 | 92k | 2.8k | 2.7 | 109 | 13 |
| `actions` (25 actions per call) | 2 | 32 | 38k | 1.2k | 2.9 | 84 | 10 |

Cards of the same screens (New Java Project, Preferences) say the same things in all three runs. `chain`
writes the longest cards but costs twice `chains`, and spreads the screens over more area names. `actions`
is cheapest, but its purposes thin out ("Opened from File > New > Java Project" instead of what the
screen is for), and one malformed answer loses the cards of 25 steps. `chains` keeps most of the detail
at half the cost of `chain`. Much of the per-call cost is the CLI's own system prompt (about 8k tokens,
cached): over HTTP the gap between the three is smaller, and so is the case for `actions`. Revisit
`actions` if the HTTP transport becomes the usual one.
