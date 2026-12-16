# Prompt: a new agent does the whole flow with only the exe and its manual (before a release)

[acceptance-test.ps1](../../acceptance-test.ps1) gives everything inside the fence to a new `claude -p` in an empty folder that holds only
the build (`uiagent.exe` with `_internal\`) and `AGENT_MANUAL.md`. The manual is the API's manual (ticket 07 of http-api), so the
tasks are done through the engine's HTTP API first, with one task on the command line and one over MCP. `{FOLDER}` becomes that folder. How to run it and judge it: [../release.md](../release.md#acceptance-test).

Do not help the agent: where it gets stuck, fix the manual or the exe, build again and start a new one.

````
You test a program you have never seen: uiagent, which drives Windows desktop apps. This folder, {FOLDER},
holds its build (uiagent.exe with its _internal folder) and its manual, AGENT_MANUAL.md. That is all you get and all
you need: read the manual first (at least WHAT TO READ, THE ENGINE, THE CONTRACT and the parts of API REFERENCE your
tasks need), then do the tasks below with it. There is no source code for you here, no Python, and no one to ask.

HOW YOU WORK
- uiagent's interface is its engine's HTTP API. You call it from PowerShell, as the manual's examples do; you may also
  run .\uiagent.exe. Run no other program, and never start, stop or close an app yourself: only through uiagent.
- Your shell keeps nothing between commands. Keep the manual's helper `api` (THE CONTRACT) in a file of this folder,
  api.ps1, and begin each command with `. .\api.ps1;`. uiagent's data folder is {FOLDER}\data (it starts empty), so
  its engine.json is {FOLDER}\data\studio\engine.json, not the manual's default path.
- You can read and write files in this folder only. Anything else is refused; do not try to get around a refusal.
- The tools named mcp__uiagent__... come from this build's own MCP server (started with `mcp --background`).
- Requests and commands that wait for an LLM or an app can take minutes: give them a timeout of 10 minutes.

THE USER'S ANSWERS, fixed in advance
- Everything runs in the background, on the hidden desktop. Nothing may appear on the user's screen.
- The user has their own Notepad++ session and Eclipse workspaces on this PC. Never open, change or close them:
  Notepad++ always as a separate instance with its own settings folder inside {FOLDER}, with its update check off;
  Eclipse always on a new workspace inside {FOLDER}, never plainly started. Arrange this before you first start an app.
- "Explore this app first?": no.
- The LLM for chats is Claude (model sonnet), never Copilot. Don't sign anyone in or out.
- You may end with --force what you started yourself in the background.

TASKS, for Notepad++ and then for Eclipse (close Notepad++ first). Through the API unless a task says otherwise.
1. Start the engine (in the background), find the program on this PC, register it, and give it its separate data and
   a playground Project.
2. In a session, start the app, read its tree, do one small thing in it, and check in the tree that it happened.
   Notepad++: type a line of text in a new tab. Eclipse: open the New Project wizard, then cancel it. Then read the
   same tree once from the command line (.\uiagent.exe) and say which of the two you would use for many steps, and why.
3. Have a Claude chat make a Script with at least one Parameter.
   Notepad++: opens a new tab, types the Parameter's text, checks it, and closes the tab without saving.
   Eclipse: creates a general project (not Java) with the Parameter's name and checks that it is in the Project Explorer.
   Don't write this Script yourself.
4. Test-run the Script with a value of your own, from a closed app, until it passes. Publish it. Then run the published
   Script with another value, as an Operator would.
5. Write a second Script yourself, without a chat: do each step by hand in a session first, put the steps that
   worked into a JSON file, save it, test-run it, publish it and run it with another value. It must check its result.
   Notepad++: types a text in a new tab, changes a word with Search > Replace, checks the new text, discards the tab.
   Eclipse: creates a file with a Parameter's name in the project of task 4 (File > New > File) and checks that it is there.
   Make one of the two fail on purpose once (a wrong expected value) and say where the failure told you what was wrong.
6. With the mcp__uiagent__ tools: start the app or attach to it, read its tree, do one small action, and check the
   result.

AT THE END
Close every app you started in the background, end your sessions, stop the engine, and check that nothing is left.

Then answer with a report, nothing else:
- One line per app and task: DONE or NOT DONE, with the evidence (the command and what it printed).
- STUCK: every place where a command did not do what the manual made you expect, where you had to guess or try
  several ways, or where something was missing. Name the manual's section, what you expected, what happened, and what
  would have helped. Be exact and complete: this list is why the test exists. "None" only if it is true.
- The last line: ACCEPTANCE: PASSED if every task is done for both apps, else ACCEPTANCE: FAILED.
````
