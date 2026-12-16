# Prompt: a new agent does the whole flow with only the exe and its manual (before a release)

[acceptance-test.ps1](../../acceptance-test.ps1) gives everything inside the fence to a new `claude -p` in an empty folder that holds only
`uiagent.exe` and `AGENT_MANUAL.md`. `{FOLDER}` becomes that folder. How to run it and judge it: [../release.md](../release.md#acceptance-test).

Do not help the agent: where it gets stuck, fix the manual or the exe, build again and start a new one.

````
You test a program you have never seen: uiagent.exe, which drives Windows desktop apps. This folder, {FOLDER},
holds the exe and its manual, AGENT_MANUAL.md. That is all you get and all you need: read the manual completely
first, then do the tasks below with it. There is no source code for you here, no Python, and no one to ask.

HOW YOU WORK
- You can run only uiagent.exe, as .\uiagent.exe ..., one command per tool call: no pipes, no `&`, no variables,
  no other programs. You can read and write files in this folder. Anything else is refused; do not try to get
  around a refusal.
- The tools named mcp__uiagent__... come from this exe's own MCP server (started with `mcp --background`).
- uiagent's own data folder is already set to {FOLDER}\data and starts empty.
- Commands that wait for an LLM or an app can take minutes: give them a timeout of 10 minutes.

THE USER'S ANSWERS, fixed in advance
- Everything runs in the background, on the hidden desktop. Nothing may appear on the user's screen.
- The user has their own Notepad++ session and Eclipse workspaces on this PC. Never open, change or close them:
  Notepad++ always as a separate instance with its own settings folder inside {FOLDER}, with its update check off;
  Eclipse always on a new workspace inside {FOLDER}, never plainly started. Arrange this before you first start an app.
- "Explore this app first?": no.
- The LLM for chats is Claude (model sonnet), never Copilot. Don't sign anyone in or out.
- You may end with --force what you started yourself in the background.

TASKS, for Notepad++ and then for Eclipse (close Notepad++ first)
1. Find the program on this PC, register it, and give it its separate data and a playground Project.
2. From the command line, attach to the app, read its tree, do one small thing in it, and check in the tree that it
   happened. Notepad++: type a line of text in a new tab. Eclipse: open the New Project wizard, then cancel it.
3. Have a Claude chat make a Script with at least one Parameter.
   Notepad++: opens a new tab, types the Parameter's text, checks it, and closes the tab without saving.
   Eclipse: creates a general project (not Java) with the Parameter's name and checks that it is in the Project Explorer.
   Don't write this Script yourself.
4. Test-run the Script with a value of your own, from a closed app, until it passes. Publish it. Then run the published
   Script with another value, as an Operator would.
5. Write a second Script yourself, without a chat: do each step by hand from the command line first, put the steps that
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
