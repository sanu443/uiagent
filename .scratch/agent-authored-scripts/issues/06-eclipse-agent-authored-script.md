# 06: Eclipse: an agent writes, tests and hands over the Java-project Script

**What to build:** The spec's Eclipse task done end to end through the headless Author client: Claude Code says only what a person would say, and the Script chat's agent looks at Eclipse with its MCP tools, tries the steps in the playground Project, and hands over a step-list Script that creates project `ScriptDemo` with source folder `src`, packages `app` and `app.util`, classes `app.Main` (prints a greeting) and `app.util.Text` (one static method), and folder `docs` with `README.txt` holding one line. Parameters: project name, greeting text. Run with the Copilot provider, then again with Claude to compare.

**Blocked by:** 01 (Author client), 03 (context menus)

**Status:** ready-for-agent

- [ ] Eclipse has a playground Project (a fresh copy of the template workspace) registered in Studio
- [ ] The Script is Published and passed its Test run twice from a fresh start (Eclipse closed, Sandbox reset)
- [ ] After each run the oracle check (read-only UIA tree) finds the folders, packages, classes and file, and the editor or file shows the expected text
- [ ] The generated Python runs the Script from the terminal too
- [ ] A report in this feature's runs folder: provider, turns, Test runs until it passed, what failed and why, run time, the methods used per step (pattern / native menu / context menu / keyboard), and whether everything went through the Studio API
- [ ] An opt-in integration test (gated by an environment variable, like the existing Eclipse ones) reruns the Published Script and the oracle
- [ ] Everything the tests created is removed; the Script chats stay on disk as the transcript
