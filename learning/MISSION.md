# Mission

## Why

I want to understand, end to end, how uiagent drives a Windows desktop app through pywinauto and UI Automation:
how it reads an app, how it acts on it without mouse or keyboard, and how a working run becomes a Script. I need
this to explain the project to others (a presentation), to judge where it will fail (drawbacks), and to reason
about new apps such as vFlash at work.

## What success looks like

- I can draw the architecture (agent → Session → pywinauto/comtypes → UIA / window messages → app) from memory.
- Given an action on a real app, I can predict the `method` uiagent reports and the lines of its change report.
- I can walk someone through the Notepad++ run step by step, and turn a run into a Script.
- I can sort a new app's risk in a minute from its UIA tree, using the known drawbacks.

## Out of scope (for now)

Exploration and the App Model internals, Studio's GUI, the release pipeline.

*Written 2026-12-18 from the first /teach request; not yet confirmed by the learner: correct it if the reason is
different.*
