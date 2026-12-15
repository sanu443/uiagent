# 06: Eclipse: an agent writes, tests and hands over the Java-project Script

**What to build:** The spec's Eclipse task done end to end through the headless Author client: Claude Code says only what a person would say, and the Script chat's agent looks at Eclipse with its MCP tools, tries the steps in the playground Project, and hands over a step-list Script that creates project `ScriptDemo` with source folder `src`, packages `app` and `app.util`, classes `app.Main` (prints a greeting) and `app.util.Text` (one static method), and folder `docs` with `README.txt` holding one line. Parameters: project name, greeting text. Run with the Copilot provider, then again with Claude to compare.

**Blocked by:** 01 (Author client), 03 (context menus)

**Status:** done

- [x] Eclipse has a playground Project (a fresh copy of the template workspace) registered in Studio
- [x] The Script is Published and passed its Test run twice from a fresh start (Eclipse closed, Sandbox reset)
- [x] After each run the oracle check (read-only UIA tree) finds the folders, packages, classes and file, and the editor or file shows the expected text
- [x] The generated Python runs the Script from the terminal too
- [x] A report in this feature's runs folder: provider, turns, Test runs until it passed, what failed and why, run time, the methods used per step (pattern / native menu / context menu / keyboard), and whether everything went through the Studio API
- [x] An opt-in integration test (gated by an environment variable, like the existing Eclipse ones) reruns the Published Script and the oracle
- [x] Everything the tests created is removed; the Script chats stay on disk as the transcript

## Comments

2026-12-15. Report: `.scratch/agent-authored-scripts/runs/eclipse-06.md` (evidence in `runs/eclipse-06/`). Both
Published Scripts and their chats (the transcripts): `workspace/apps/eclipse/scripts/` (`set-up-a-small-java-project`
by Copilot, `set-up-a-small-java-project-2` by Claude); app facts: `workspace/documentation/eclipse/notes.md`.

- Ran on its own Studio (port 8773, `UIAGENT_STUDIO_DIR=%LOCALAPPDATA%\uiagent\studio-eclipse`) with an app
  "Eclipse (playground)" (window `^uia06play -`) and a playground Project (fresh copy of the template workspace),
  both registered through the API. The App Model's `profile.json` (`open_project`) had to be written by hand; the
  fresh start (stop the sandbox Eclipse, recopy) is outside Studio. The user's own Eclipse was never touched.
- **Copilot:** 5 author turns, 1 Approval, 3 revisions, 6 Test runs: 2 agent mistakes (Location field), 1 format
  mistake (`expanded`), 3 failures that were uiagent bugs (fixed below), then 2 passes from a fresh start (110 s,
  134 s). **Claude:** 1 turn, 1 revision, 2 passes (125 s, 129 s; one with another greeting); not blind: it read
  Copilot's draft from the shared App Model.
- Oracle (`tests/integration/test_eclipse_authored.py`, read-only UIA tree + files, native client instead of the
  planned bridge, which Bitdefender blocks) found everything after every passing run; it reports all 11 items
  missing on a fresh workspace. Generated Python from the terminal: passed with other values. Integration test
  (`UIAGENT_ECLIPSE_AUTHORED=1`): both Published Scripts, 2 passed in 326 s.
- Methods: 7 native-menu steps (`WM_COMMAND`), the rest UIA patterns (Value, Invoke, SelectionItem, Toggle,
  ExpandCollapse; editor text = ValuePattern on StyledText). No keyboard, no mouse. Neither agent needed a context
  menu (File > New > Folder exists); a separate probe confirmed `context_menu` New > Folder on the tree headless.
- General fixes found by this run (TDD, unit suite green after each): chats attach only to their app's window
  (1e85247); Project detection reads the Win32 caption, so the playground chat is a Sandbox and Test runs don't ask
  (ff151f8, fc7c81e); LegacyIAccessible fallback on pywinauto 0.6.9 (7b2a3a0, 95921fc); the Script runner waits out
  a snapshot with no window and a COMError while a window closes (bafe698, b0123fb, 828afee); "Show code" Python
  names the app (3a7d4fd).
- Docs: `docs/studio.md`, `docs/limitations.md` (agent-authored Scripts, chat attach pin, caption), ASSUMPTIONS A9,
  `AGENTS.md` (tests), `workspace/AGENTS.md` (Eclipse app), `README.md` (`ui_attach`).
- Commit closing the ticket: e9a9f58 (Scripts, chats, report, oracle/integration test, docs).
- Cleanup: sandbox Eclipses, playground workspace, the run Studio and its folder, integration-test workspaces removed.
