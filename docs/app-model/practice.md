# Practice: verified Capabilities and Sandboxes

Part of the [App Model guide](../app-model.md). Read it to change how a Goal becomes a verified Capability: the Capability format, the Runner, the fix loop, Sandboxes.

- **Code:** `uiagent/explore/practice.py` (`practice`, `Runner`, `CommandSandbox`, `WorkspaceSandbox`, `make_sandbox`, `PracticeRefused`), `check_capability` in `agent.py`.
- **Called by:** `fill_gap` in `lookup.py` (and so `ui_learn`); `practice()` directly. The `Runner` (and
  `StepFailed`, `report`) is also the engine of the Script runtime, `uiagent.script.run` ([studio guide](../studio.md#scripts)):
  keep its step schema and failure messages stable. A Script run makes it `scoped`: a step whose target names its window
  (`window "X" >> …`) reads only that window, and a `menu` step reads nothing; Practice keeps whole reads, because
  `seen_states` learns from every window.
- **Waiting and reading** ([adr/0006](../adr/0006-ask-the-cheapest-source-that-can-tell.md), [limitations.md](../limitations.md),
  "Speed and turns"): `Runner.until` is the one loop of every wait (`find`, `wait`, a Script's checks): `look`, then `_pause`.
  `look` searches the tree an earlier step kept (`keep`, dropped by any action), else reads one window or the app. Something new
  that waits uses `windows()` (before) and `changed(seen, seconds)` (sleeps until the window list differs, cancel ends it). A
  Backend without `window_list`, `has_menu`, `answering` and `window_enabled` (wakes a wait for a disabled control) is polled as before.
- **An action waits until it can be done**, within the step's timeout: `usable` (its control is there and enabled; `close`, a checkbox
  already as wanted and a denied control don't wait) and `_choose_menu` (the item is disabled or missing, or there is no menu yet).
  Nothing is sent before. Out of time, the words are `actions.still_disabled`, as for `ui_act`.
- **After an action** `_after` ends the step when the next one can start. `then` (`script.checks_after`) holds the checks that follow: if
  one of them may have held before the action, it could pass on the old screen, so the app gets the old pause first. With None another action follows, and `_reacted`
  waits at most `model.REACTION_SECONDS` (2 s) for a change: another window list (no read), or another look of the windows read for the step
  (`_look_of`: not the focus), and keeps that tree for the next step. Past it, `no_reaction`. Not waited for: an action that can't
  change anything (`model.changes_nothing`), a password field, a busy app. Typed text must have arrived (`_arrived`), except before a
  `menu`, whose command is posted behind it. After a file dialog's name (`held`) the tree from before the write serves the next
  action's search only (`_stale`): an action whose reaction is told by comparing reads the app again first.
- **A Script's `click`** goes through the Backend's `click` (`Runner.messages`, set by `script.run`; Practice and Surveys use `act`),
  which posts a message click when no pattern works ([limitations.md](../limitations.md), "Disguised controls") and answers the
  method (`Runner.method`, in the step event). After `message:click`, with no check following, `_must_react` waits up to the step's whole timeout
  for a change and fails the step without one. A minimized window is shown for the click, so the tree to compare with is read
  right after that, before the click is sent (`shown`).
- **Checks:** `tests/unit/test_script_message_click.py`, `test_script_reaction.py`, `test_script_usable.py`, `test_explore_practice.py`, `test_runner_steps.py`, `test_script_wakes.py`; on Eclipse `tests/integration/test_explore_eclipse.py::test_goal_create_java_project_becomes_a_verified_capability`.

## Practice: verified Capabilities

```python
from uiagent.explore import practice
report = practice("eclipse", backend, agent, "create a Java project", sandbox=None, retries=2)
```

`explore/practice.py`. **Refuses to run** (`PracticeRefused`) without a Sandbox: pass any object with
`reset()`, or declare one in the profile (`CommandSandbox`).

1. `agent.propose_capability(goal, context)`: `context` = the known areas (to pick the Capability's
   area from), every State (title, purpose, its Screen card's constraints, controls, measured fields, how to reach it by
   Transition name) and the verified Capabilities. The prompt tells the agent to follow the constraints: a
   card that says what does not work there (Excel's Sort dialog lists, noted from a chat or by hand with
   `knowledge.note_screen`) steers it to what does.
2. Each attempt: `sandbox.reset()`, then the `Runner` executes the steps (params substituted from each
   param's `example`) and checks the postcondition by polling the tree. Practice is the only mode that
   may press OK/Finish/Apply; every other deny-listed menu path or button (the Survey's `DENY` plus the
   profile's `deny`) is refused as a failed step, so it goes to the fix loop and never runs.
3. Pass → `status: verified`, `verified_on: {app_version, date}`. Fail → the failure (`step`,
   `error`, `change`: windows opened/closed and what changed in the rest, plus the windows open now)
   goes to `agent.fix_capability`, up to `retries` times. Out of retries, or a malformed fix
   (`agent_error` in the report) → saved with `status: described` and `last_failure`.
4. The Capability records the States it went through (`screens`); its area is the agent's, else the
   first touched card's, matched to a known area by `AppModel.area_name`. The area guide and those Screen cards link it by name. A verified Goal gets
   `status: verified` and the Capability's name in the index.

Report: `capabilities_verified`, `attempts`, `tokens`, `capability`, `status`, `last_failure`.

### Capability format (`capabilities/<name>.json`)

`name`, `goal`, `area`, `params` (`{name: {example, description}}`), `preconditions` (text),
`steps` (recipe step format: `menu` with `value`, `click`, `set_value`, `select`, `toggle`, `check`,
`uncheck`, `expand`, `close`, `wait` with `state`, `timeout` and the other keys of a check (`script.STATES`, `script.CHECK_KEYS`; an unknown one fails); targets are uiagent
selectors), `postcondition` (`[{target, state}]`), `status`, `verified_on`, `screens`, `attempts`,
`last_failure`. `agent.check_capability` validates the shape before anything runs.

### Sandbox in the profile

```json
{"sandbox": {"reset": ["powershell", "-File", "reset-workspace.ps1"], "start": ["eclipse.exe", "-data", "C:\\scratch\\ws"], "wait": 20}}
```

`reset` runs to completion, `start` is launched, then `wait` seconds pass (`CommandSandbox`).

For apps that keep their state in a workspace folder, name it instead (`WorkspaceSandbox`):

```json
{"sandbox": {"workspace": "%LOCALAPPDATA%\\uiagent\\sandbox\\eclipse-ws",
             "template": "%LOCALAPPDATA%\\uiagent\\sandbox\\eclipse-template",
             "restart": ["${app_exe}", "-data", "${workspace}", "-nosplash"], "wait": 120, "settle": 15}}
```

Each reset stops the process the backend is attached to, replaces `workspace` with a copy of
`template` (or an empty folder), runs `restart` (`${app_exe}` = the stopped app's exe, `%VARS%`
expanded), calls `backend.attach(new_pid)`, and waits for a window with a menu bar plus `settle`
seconds. An app without a native menu bar (Excel's ribbon) names a selector instead: `"ready": "#A1"`
waits until it matches in the main window. A workspace less than three folders deep, or the home folder, is refused (`PracticeRefused`).
The attached app is stopped only if its command line names the sandbox workspace: an instance the user
started on their own workspace is refused (`PracticeRefused`), never killed. So `ui_learn` needs the
app started on the sandbox workspace, or no app attached.
`make_sandbox(spec, backend)` picks the class. The Eclipse template is a workspace with Welcome closed and
Package Explorer open, saved by File > Exit, so a new project shows up as a `treeitem` to check.
