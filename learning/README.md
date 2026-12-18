# Learning uiagent: how it drives Windows apps through pywinauto and UI Automation

A short course, made with `/teach` on 2026-12-18. Open the HTML files in a browser (double-click works: everything
is local, with relative links). Start with the presentation, then do the lessons in order.

| Start here | What it is |
|---|---|
| [presentation.html](presentation.html) | 17 slides: problem, architecture, UIA tree, pywinauto vs uiagent, the three channels, the click ladder, one `ui_act`, the Notepad++ walkthrough, Scripts, waiting, drawbacks, ideas. Arrow keys to move; Ctrl+P prints one slide per page |
| [lessons/0001-how-uiagent-sees-a-window.html](lessons/0001-how-uiagent-sees-a-window.html) | Reading: the UIA tree, what pywinauto contributes, the CacheRequest, Nodes, refs, selectors |
| [lessons/0002-how-uiagent-acts-without-input.html](lessons/0002-how-uiagent-acts-without-input.html) | Acting: UIA patterns, window messages, physical input; the click ladder; menus by `WM_COMMAND`; typing by `WM_CHAR`; watch and diff |
| [lessons/0003-notepad-plus-plus-walkthrough.html](lessons/0003-notepad-plus-plus-walkthrough.html) | A real run on Notepad++, step by step, then the same task as a Script; a plain-pywinauto sketch for contrast |
| [lessons/0004-drawbacks-and-ideas.html](lessons/0004-drawbacks-and-ideas.html) | Where the approach fails (with the project's evidence), a one-minute risk check for a new app, ideas |
| [reference/cheatsheet.html](reference/cheatsheet.html) | One page to keep: glossary, ladders, selectors, commands, code map |

## Files

| Path | Holds |
|---|---|
| `diagrams/01-architecture.svg` | The layers, from the caller to the target app, and the three channels |
| `diagrams/02-one-action.svg` | The 8 steps of `Session.act`, with a real reply |
| `diagrams/03-click-ladder.svg` | How `actions.click` chooses a method |
| `diagrams/04-notepad-plus-plus-sequence.svg` | Sequence diagram of the walkthrough |
| `diagrams/05-cost-of-asking.svg` | ADR 0006's measurements: window list vs UIA reads |
| `captures/notepad-plus-plus-2026-12-18.md` | The real commands and replies the walkthrough quotes, and how to re-create them |
| `assets/course.css`, `assets/quiz.js` | Shared stylesheet and quiz widget of the lessons (copied from the RAG course in `home-repo/learning/rag/`) |
| `assets/deck.css`, `assets/deck.js` | The slide deck's stylesheet and keyboard navigation |
| `MISSION.md`, `NOTES.md`, `RESOURCES.md`, `learning-records/` | The teaching workspace's state: why, preferences, sources, what was learned |

Nothing here is used by uiagent's code or tests. When the code changes what a lesson describes, re-capture with the
commands in `captures/` rather than editing the output by hand.
