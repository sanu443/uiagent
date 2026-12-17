---
name: add-script
description: Create a deterministic uiagent Script that automates a desktop app, test it on the real app, clean up, and make it runnable with one click in uiagent Studio. Use when the user says "add a script for <app> that …", "automate <something> in <program>", or names a program and a workflow to repeat.
---

# Add a Script

The user names a program and a workflow. You do everything else: find and register the program, agree the
steps, explore, write the Script, test it until it is deterministic, clean up, and document. The user then runs
it from Studio's sidebar (▶). Work from the workspace folder (`uiagent\workspace`); paths below are relative to it.

## 1. The app

- `apps/<id>/app.json` exists? Use it. Otherwise find the program:
  `py -c "import uiwork, json; from uiagent.studio import store; print(json.dumps(store.find_programs('<name>'), indent=1))"`
  Pick the right hit (ask only if two are equally plausible), write `apps/<id>/app.json`
  (`id` lowercase-dashes; `window` a regex on the main window title), then `py register.py <id>`.
- Read `documentation/<id>/notes.md` if it exists: earlier selectors, limits, what was verified.

## 2. Agree the steps

Restate the workflow as a short numbered list of user-visible steps plus the values that change each run
(those become Parameters). Ask once, only about real choices (which values vary, what counts as done). Don't
quiz the user on things you can find out by looking at the app.

## 3. Explore

- Open the app, then `py peek.py "<title regex>" --interactive` (whole tree) or `--find "<text>"` (one control and
  what `read` returns). Prefer AutomationId (`aid`), then role + name. Never coordinates.
- Settle every step on the real app: which control, which action (invoke/select/toggle/expand/set_value), what
  proves it worked (a window appears/closes, a value changes).
- If the window shows no content (peek reports a tree of a few nodes), stop: record it in
  `documentation/<id>/notes.md` and tell the user. Don't change uiagent to fit one app.

## 4. Write the Script

- **Step list** (default; Studio shows the steps and a typed form): `apps/<id>/scripts/<script-id>/script.json`,
  format in the repo root (`..`): `uiagent/script.py` docstring, example `SCRIPT_EXAMPLE` in `uiagent/studio/store.py`.
  Steps: `menu`, `click`/`invoke`, `set_value`, `select`, `check`/`uncheck`, `expand`, `close`, `wait`, `expect`.
  Give it a `postcondition`. After an action that changes the screen, `wait` for something only the new screen has: without
  it the next action comes at the first visible change, or after 2 s, and can land on the old screen. A step marked
  `no_reaction` in a run is where to add one, unless that action really shows nothing. `click` also works on a text that only
  the app knows is clickable (`method: message:click`); it fails when nothing changed, unless an `expect` or `wait` follows.
- **Python Script** (when it must read values back or needs logic):
  `apps/<id>/scripts/<group>/<name>.py`, first line `# uiagent-script: {"title", "group", "status": "draft",
  "params": {...defaults}, "description"}`, every action inside `with W.step("…"):` using `uiwork`. Copy the shape
  of `apps/windows-settings/scripts/display/read_main_display.py`. Print results as `Name: value` lines.

## 5. Test until deterministic, then clean up

- `py run.py <id> <script> [--param k=v]`. Pass it **twice**, once with the app closed (the Script must open it)
  and once with the app already open on another screen.
- Leave the app as you found it: close dialogs and windows the test opened, delete what the test created (files,
  projects, entries), restore settings it changed. Prefer test values that are easy to spot and remove
  (`uiagent-test-…`). If something can't be undone, ask before running that step.
- Set `"status": "verified"` once both runs pass.

## 6. Document and hand over

- Append to `documentation/<id>/notes.md`: the Script, the selectors it relies on, limits found, date verified.
- Update the Apps table in `AGENTS.md` if the app is new or its status changed.
- Tell the user: "In Studio, pick <app> and press ▶ next to <title>" (Studio: `py -m uiagent studio` from the
  repo root, one folder up), and the terminal form `py run.py <id> <script>`.
