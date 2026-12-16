# AGENT_MANUAL.md gaps: an agent that has only the exe and the manual, working through the HTTP API

Source: `.worktrees/uiagent/api-integration/AGENT_MANUAL.md` (2770 lines), read on its own.
Goals I planned: A. Notepad++ (new tab, type a Parameter, Save As to a path, publish, run in the background with another
value, check the file), done once through a chat and once by hand with sessions. B. vFlash (register, explore, open a
project file, flash, wait for the end, read the result; also the app already open, a dangerous step, a hung app, and a
long run that outlives the shell).

Kinds: **blocker** = the agent can't finish, or does something unsafe, using only the manual. **slows** = the agent can
finish, but only after guessing, trial and error or a CLI detour. **nit** = wording or consistency.

## The plan in short (sections and routes used)

A, by hand: GET IT, then `engine start --background --json` (CLI; THE ENGINE), then the `api` helper (THE CONTRACT). Then
`GET /api/programs?q=notepad`, `POST /api/apps`, a profile.json file in model_dir (needs gap 1), `POST /api/apps/APP/projects
{path, playground}`, `POST /api/apps/APP/explore-first {answer:"no"}`, `POST /api/sessions/npp/start {args:{app,
new_instance:true}, background:true}`, then `call/ui_snapshot`, `call/ui_act` (menu File > New, type, menu File > Save As...,
type the path into the file dialog, click Save). Then `DELETE /api/sessions/npp`, `POST /api/apps/APP/scripts {script}`,
`POST .../run {test:true, wait:false}` (answering `danger`, `already_open`, `no_playground`), `GET /api/operations/ID`,
`POST .../publish`, `POST .../run {published:true, values, confirm, new_instance, wait:false}`, a poll, and the file
checked with `Get-Content`.
A, by chat: `POST /api/settings {provider}`, `GET /api/providers/claude/status`, `POST /api/apps/APP/chats {project,
provider, background}`, `POST /api/apps/APP/chat {chat_id, message, wait:false}`, then a poll, approvals, the Script id
(needs gap 9), and then the same as by hand from the test run on.
B: `GET /api/programs?q=vflash`, `POST /api/read/windows`, `POST /api/apps`, profile.json (`open_project`,
`shares_user_settings`, `deny`), `POST /api/apps/APP/projects`, `POST /api/apps/APP/explore {mode:survey}`, `POST
.../jobs/JOB/start`, `GET /api/apps/APP/page?path=index.md`, sessions to try the steps, a Script with `danger`, a test run,
publish, a published run with `wait:false`, polling across shells, then `POST /api/operations/ID/cancel` or session kill
for a hang.

---

## Gaps

### 1. [blocker] No route tells you an app's `model_dir`, so profile.json can't be placed through the API
- **Section:** API REFERENCE > Apps; THE WHOLE FLOW > `profile.json`; WORKED EXAMPLE 1.
- **Missing:** `POST /api/apps` "answers it", but the manual never lists the fields of the answer. There is no `GET
  /api/apps` and no `GET /api/apps/APP`. `GET /api/state` has `.apps`, but its fields aren't listed. The only documented
  source of `model_dir` is the CLI `app list --json`. No route writes profile.json either.
- **Why it blocks:** the `new_instance` and `open_project` command lines, `deny`, and `shares_user_settings` all live in
  profile.json. Without it, `new_instance:true` has nothing to run. For vFlash, without a `deny` list, a Survey may open
  "Flash..." (gap 10).
- **Fix:** under `POST /api/apps` write: "Answers the app: `{id, name, exe, process, window, model_dir, docs_dir,
  profile}`. `GET /api/state` `.apps` has the same objects." Also add `GET /api/apps/APP` and `POST /api/apps/APP/profile
  {profile}` ("writes profile.json into model_dir, answers it"), or at least the sentence "write `<model_dir>\profile.json`
  yourself, UTF-8 without a BOM".

### 2. [blocker] How the app id is made is not stated, and the helper example contradicts itself
- **Section:** THE CONTRACT > the helper `api`; API REFERENCE > Apps.
- **Wrong:** the example runs `POST /api/apps @{name="Notepad++"; ...}` and then calls `/api/apps/notepad/scripts/new-tab/run`.
  The Requests paragraph gives `notepad-plus-plus` as an example id, and `id?` "with id: changes it", so you can't choose
  the id when you create the app. A Script id is "made from the title", and the rule isn't given either.
- **Why:** every later route needs APP and SCRIPT. An agent that copies the example gets 404.
- **Fix:** "The answer's `id` is the APP of every route; keep it (`$app = (api POST /api/apps @{...}).id`). The id is the
  name in lowercase, with runs of other characters turned into `-` (`Notepad++` -> `notepad-plus-plus`). `POST
  /api/apps/APP/scripts` answers the Script's `id` the same way." Then make the example consistent.

### 3. [blocker] A Script run over HTTP has no `background` field; where it runs depends on an engine desktop that only the CLI sets
- **Section:** API REFERENCE > Parameters and runs (`POST .../run`), Exploration (`jobs/JOB/start`), Chats; BACKGROUND.
- **Missing:** `POST /api/runs` and the sessions routes take `background`, but `.../scripts/SCRIPT/run` and
  `jobs/JOB/start` don't. Only BACKGROUND (a CLI section) says that a run happens on the engine's desktop, and that
  `engine start --background` is the only way to choose it.
- **Why:** an agent that talks HTTP to an engine started by Studio or a plain command runs the app on the user's screen,
  or gets `already_open` with no clear way out.
- **Fix:** in THE ENGINE add: "Runs, chats and Explorations started over HTTP work on **the engine's** desktop (`GET
  /api/engine` `.desktop`: null = the user's). For background work, start the engine with `uiagent.exe engine start
  --background` before anything else; an engine already on the user's desktop must be stopped first (`POST
  /api/engine/stop`; `in_use` -> ask the user)." Under `.../run` add: "No `background` field: see THE ENGINE."

### 4. [blocker] No HTTP way to list or close apps left on the hidden desktop, or to end a hung one
- **Section:** API REFERENCE (missing); BACKGROUND; COMMON FAILURES ("the app needs the user").
- **Missing:** `background list/close [--force]` exists only as a command. `DELETE` and `kill` of a session never close the
  app. A hung vFlash on the hidden desktop can't be seen or closed by the user, yet COMMON FAILURES says "the app needs the
  user".
- **Why:** every test run leaves the app open ("A Test run from a closed app proves the most"). Over HTTP you can't get
  back to a clean start, and a hung app stays.
- **Fix:** add `GET /api/background` (`{apps: [{pid, process, window}]}`) and `POST /api/background/close {pids?, force?,
  timeout?}` (answers closed and still-open apps). Or say plainly: "CLI only: `uiagent.exe background close [--force]`".
  In COMMON FAILURES, for a hung app on the hidden desktop: "`background close PID --force`; tell the user that unsaved
  work is lost".

### 5. [blocker] A long run's progress can't be followed from PowerShell, and the polling pattern isn't written down
- **Section:** THE CONTRACT > Long operations and the helper; API REFERENCE > Long operations.
- **Missing:** the helper says "a stream comes back as its text once it ended", so `GET /api/operations/ID/events` blocks
  until a 20-minute flash ends, and the shell times out. `GET /api/operations/ID` gives `state` and an event count, but not
  the current step or the last event. There is no non-blocking "events so far" call (such as `?wait=0` or `?until_now=1`).
- **Why:** the requirement "a run that takes many minutes while your shell times out" is not covered for PowerShell. The
  Python `events()` has `timeout=3600`, and a run longer than an hour raises.
- **Fix:** add `?follow=0` to the events route ("answers the events kept after N and closes at once") and `last` (the
  newest event) to `GET /api/operations/ID`. Then add a recipe: "Start with `wait:false`, save `id` to a file. Each shell
  call: `api GET /api/operations/$id` -> `state`; `api GET "/api/operations/$id/events?after=$n&follow=0"` -> new steps;
  keep `$n`. After it ends: `result.run` -> `GET .../runs/RUN` (kept on disk; the operation lasts only 30 minutes)."

### 6. [blocker] A Script can't wait out a long busy period (flash), and the rules for long waits aren't given
- **Section:** SCRIPTS (`wait`, `timeout`); LIMITATIONS (an app that doesn't answer); API > Long operations (cancel).
- **Missing:** (a) the largest allowed step `timeout`. (b) What a `wait` step does while the app "does not answer" (a
  WinForms UI thread busy flashing): does it fail at once, or keep waiting until `timeout`? (c) Cancel stops "a run after
  its current step": does that cancel a `wait` of 1800 s?
- **Why:** this is the core of the vFlash goal. Guessing wrong fails every flash, or leaves an uncancellable run.
- **Fix:** in SCRIPTS: "`timeout` has no upper limit (or: max N s). While the app does not answer, `wait` and `expect`
  keep trying until their `timeout`; only then does the step fail with `does not answer`. Cancel interrupts a waiting step
  within about 1 s."

### 7. [blocker] A Script can't check a progress bar or hand back a result value
- **Section:** SCRIPTS (check keys); tree field `range_value`; LIMITATIONS ("checks the tree only").
- **Missing:** the check keys have no `range_value` (progress bar = 100), and there is no step that captures a control's
  text into the run result. A run's record shows `found` only for a failed step.
- **Why:** "wait for completion and read the result" needs a second session after the run, to read the status text. That
  race with closing the app is not documented.
- **Fix:** add the check keys `range_value`, `range_min` and `range_max`, and a step `{"do": "read", "target": ..., "as":
  "result"}` whose values appear in `result.outputs` and in `GET .../runs/RUN`. Until then, document the workaround:
  "after the run, `POST /api/read/find {process, background:true, args:{selector}}` reads the status text".

### 8. [slows] A `file` Parameter must exist, so a Save As target has no matching kind
- **Section:** SCRIPTS > Parameter kinds.
- **Missing:** `file`: "a path that exists". An output path doesn't exist yet.
- **Fix:** "For a path to be written, use `kind: text` (or a new `kind: save_file`: a path whose folder exists)."

### 9. [blocker] The chat flow is given only as commands; over HTTP the agent can't tell where the Script id, `ended` and approvals are
- **Section:** API REFERENCE > Chats; A CONVERSATION BY ID (CLI only).
- **Missing:** `POST /api/apps/APP/chat` answers `{ok, chat, id}`. The `script {id}` and `approval` events are in a stream
  that blocks (gap 5). The operation's `result` is `{ended, stats}`, and it isn't said whether `ended` has the same values
  as the CLI table, or where the saved Script's id is. `GET .../chats/CHAT` `messages` has no documented fields.
- **Fix:** add "A CONVERSATION BY ID over HTTP": send with `wait:false`, then poll `GET /api/operations/ID` until `state`
  is not `running` or `GET /api/apps/APP/approvals?chat=CHAT` is not empty. `result`: `{ended, script: {id, revision} |
  null, text, stats}`, with `ended` as in the table. List the fields of a message in `GET .../chats/CHAT`.

### 10. [blocker] An Exploration's deny list doesn't cover flashing words; nothing warns that a vFlash Survey can start a flash
- **Section:** EXPLORATION > What it won't do; profile.json keys for Exploration.
- **Wrong:** the skipped words are delete, remove, exit, install, update, run, build, save, import, export, replace. They
  don't include flash, program, download (to the ECU), write, erase or reset. A Survey opens every menu item that ends in
  `...` and types into the fields of each form. The COPILOT template forbids "Flash, Program, Download", but the Survey
  doesn't.
- **Fix:** add those words to the default deny list, and in EXPLORATION add: "For an app that writes to hardware (vFlash),
  put `\"deny\": \"(?i)flash|program|download|write|erase|reset|reprogram\"` into profile.json **before** the first plan,
  and read the plan's list of screens before starting it."

### 11. [slows] Where the `danger` question comes from is contradictory, and `/api/runs` never asks
- **Section:** THE CONTRACT > Questions (`danger`: "steps the App Model marks dangerous"); RULES 6 (a Script step's own
  `danger` key); `POST /api/runs`; RULES 6: "`test` and `run-script` don't ask".
- **Why:** an agent may think that a step's `"danger"` alone isn't enough without an App Model. It may also run a vFlash
  Script with `POST /api/runs {command:"test"}` and flash with no question.
- **Fix:** "`danger` is asked for a step's own `danger` key **and** for steps that the App Model's Screen cards mark.
  `POST /api/runs` never asks: for a Script with dangerous steps, use `.../scripts/SCRIPT/run`, or have the user's yes
  first."

### 12. [slows] Script steps can't handle a dialog that appears only sometimes
- **Section:** SCRIPTS.
- **Missing:** no optional or conditional step (for example `"if_exists"`, or `"optional": true`). vFlash may or may not
  ask "Project changed, save?" or "ECU already up to date". The manual points to Python Scripts for "loops", but not for
  branches.
- **Fix:** add `"optional": true` (a step whose target doesn't appear within `timeout` is skipped, not failed), or say
  explicitly: "a dialog that appears only sometimes needs a Python Script".

### 13. [slows] Python Scripts: whether `uiagent` can be imported contradicts itself
- **Section:** THE CONTRACT ("The exe has neither" `Client` nor `Session`) vs COMMANDS > `python` ("the standard library,
  pywinauto, comtypes, pywin32 and `uiagent`").
- **Why:** for the branchy vFlash flow (gap 12), the agent doesn't know whether to use `uiagent.session.Session`
  (selectors, no-input actions) or raw pywinauto.
- **Fix:** list the importable API: "In a Python Script: `from uiagent import script` (params, step) and `from
  uiagent.session import Session` (attach, snapshot, act, with selectors)". Alternatively state that only `script` is
  supported.

### 14. [slows] Encoding pitfalls in PowerShell 5.1 aren't mentioned
- **Section:** THE CONTRACT helper; examples `Get-Content new-tab.json -Raw | ConvertFrom-Json`,
  `Get-Content engine.json`, `Set-Content -Encoding utf8`.
- **Wrong:** 5.1 reads a UTF-8 file without a BOM as ANSI, so the umlauts in vFlash's German texts and selectors are
  broken. 5.1 `Set-Content -Encoding utf8` writes a BOM, and the manual doesn't say whether profile.json and script.json
  accept one. In 5.1, `Invoke-RestMethod` decodes a body that has no `charset` as ISO-8859-1.
- **Fix:** use `Get-Content -Raw -Encoding UTF8` in every example. Add "uiagent accepts a BOM in every JSON file it reads"
  (or: write with `[IO.File]::WriteAllText($p, $json, [Text.UTF8Encoding]::new($false))`). Add "answers carry
  `charset=utf-8`".

### 15. [slows] PowerShell 5.1 times out on long blocking calls
- **Section:** THE CONTRACT helper, which is "PowerShell 7 and Windows PowerShell 5.1".
- **Missing:** the helper sets no `-TimeoutSec`. A run, a chat turn or an events stream with `wait` left out can take
  minutes, and in 5.1 the stream's read timeout (300 s) ends it with a vague WebException. The helper then rethrows,
  because `ErrorDetails` is empty.
- **Fix:** add `TimeoutSec = 0` to `$a`, and write: "Never leave `wait` out for a run or a turn: always `wait=$false`,
  then poll (gap 5)."

### 16. [slows] `${...}` in PowerShell hashtables when writing a Script inline
- **Section:** API > Step-list Scripts; THE WHOLE FLOW mentions this only for chat messages.
- **Fix:** under `POST /api/apps/APP/scripts` add: "Build `script` from a file (`Get-Content -Raw -Encoding UTF8 x.json |
  ConvertFrom-Json`), or put every `${name}` in single quotes; in double quotes PowerShell replaces it with nothing."

### 17. [slows] There's no worked example for the API, only for the CLI
- **Section:** WHAT TO READ ("write a Script yourself" -> WORKED EXAMPLE, CLI only).
- **Fix:** add "WORKED EXAMPLE: NOTEPAD++ OVER HTTP". It should run, with the helper, from the engine started in the
  background to the file checked: register, profile, project, explore-first no, session start, snapshot, act, Save As,
  Script save, test run (danger -> confirm, already_open -> new_instance), poll, publish, a published run with another
  value, a poll, `Get-Content` of the file, and `background close` (CLI). It should also show that one request can raise
  several questions in a row.

### 18. [slows] Questions can come in a chain, and that isn't said
- **Section:** THE CONTRACT > Questions.
- **Fix:** "One request may ask several questions in turn (`danger`, then `already_open`). Repeat it with every answer
  so far, until it isn't a 409."

### 19. [slows] Saving a file through Notepad++'s Save As dialog isn't shown
- **Section:** SCRIPTS (only "file dialogs that ignore a set value"); WORKED EXAMPLE (closes without saving).
- **Missing:** the dialog's selectors (`window "Save As" >> edit "File name:"`, `button "Save"`), whether `type` replaces
  or appends to the prefilled name, and the "Confirm Save As / already exists" question as a dangerous step.
- **Fix:** add a Save As fragment to SCRIPTS: the steps `menu File > Save As...`, `wait window "Save As"`, `type` into
  `window "Save As" >> edit "File name:"` with `${path}`, `click button "Save"`, an optional `button "Yes"` to overwrite
  with `danger`, and `expect window[name^="${name}"]`.

### 20. [slows] Escaping in `type` isn't defined
- **Section:** SCRIPTS > `type` (`\n` Enter, `\t` Tab, `{F12}`).
- **Missing:** whether `\n` means the two characters or a newline in the JSON string, and how to type a literal `{` or
  `}`. A free-text Parameter with braces would be taken as key names.
- **Fix:** "`\n` in the JSON string (a real newline) presses Enter. `{{` and `}}` type a brace. A Parameter's value is
  typed literally (no key names)." Or document whatever the real behavior is.

### 21. [slows] "Explore this app first?" over HTTP: what happens if you don't answer it
- **Section:** THE CONTRACT ("a standing question of its own"); MCP TOOLS ("ui_start answers with app_model").
- **Missing:** whether `POST .../chats` or `sessions/NAME/start` refuses until it is answered, with which status and body
  (409? `ok:false`?), and whether `args.explore:false` on `start` equals `POST explore-first {answer:"no"}`.
- **Fix:** "Until it is answered: `sessions/NAME/start` answers `{ok:false, error, app_model:false}`, and `POST .../chats`
  answers 409 `explore_first` (answer_with `explore`). `args.explore` records the same answer as the route."

### 22. [slows] The MCP tools' argument types over HTTP are unclear
- **Section:** MCP TOOLS (names), COMMAND REFERENCE > `call` (`--checks JSON`, `--expect JSON`, `--steps JSON`).
- **Missing:** whether `checks`, `expect` and `steps` are JSON arrays or strings in `args`, and what the shape of each
  tool's `result` is (`ui_snapshot`: text or `{snapshot}`?).
- **Fix:** add one line per tool, or give `GET /api/tools` the input schemas: "an option that takes JSON is that JSON
  value in `args` (an array, not a string). `ui_snapshot` `result`: `{snapshot: TEXT, ...}`."

### 23. [slows] Snapshot argument names differ between routes
- **Section:** Reads (`snapshot {root, interactive, offscreen, max_nodes}`) vs sessions (`ui_snapshot` `interactive_only`,
  `include_offscreen`, `max_depth`).
- **Fix:** keep both, but show them next to each other: "`/read/snapshot` uses the command's names (`interactive`);
  `call/ui_snapshot` uses the tool's (`interactive_only`)."

### 24. [slows] Which revision `POST .../run` runs when neither `published` nor `test` is sent
- **Fix:** "Neither: the newest revision on whatever the app shows (as `operator run --draft`)", or whatever it is.

### 25. [slows] `already_open` on sessions puts the answer inside `args`, but the 409 doesn't say so
- **Section:** Sessions; Questions table (`answer_with: new_instance`).
- **Fix:** make the 409 body (and the table) say `answer_in: "args"` for sessions, or accept a top-level `new_instance`
  on `attach` and `start`.

### 26. [slows] For a hardware app, nothing explains how to develop a Script without running the dangerous step
- **Section:** SCRIPTS; API > runs; `POST /api/runs` options `start, goal, strict...`.
- **Missing:** a "run up to step N" or "stop before the first dangerous step" option. A test run of a vFlash Script
  flashes for real (LIMITATIONS: "hidden, not simulated").
- **Fix:** add `until` (the index of the last step to run) to `.../run` and `POST /api/runs`, or document: "test the steps
  before the dangerous one in a session (`ui_batch`), and run the whole Script only with the user's yes".

### 27. [slows] vFlash's "already open", single-instance apps and `switch` aren't explained for an app with a project file
- **Section:** Questions (`project_open`: `switch` `open|restart|here`); profile.json; LIMITATIONS > Background.
- **Missing:** what `here` does (run in the Project that is open now?). How `open_project` with `${project}` works for a
  **file** Project. What to do when `new_instance` hands over to the user's copy, which then shows on the screen (a
  single-instance app).
- **Fix:** define the three answers: open = open the target in the running app; restart = close and start on the target,
  losing unsaved work; here = run in the Project that is open. Add "a file Project: `open_project` gets the file path as
  `${project}`". Add "single-instance apps (many Vector tools): `new_instance` is refused with `already_open`; ask the
  user to close their copy".

### 28. [slows] How to get a run's id after a lost shell, and how long it stays
- **Section:** Long operations (operations are kept 30 minutes); `X-Operation` header (Invoke-RestMethod hides headers).
- **Fix:** "When the shell lost the id: `GET /api/operations` (newest first; `app`, `title`, `state`). After 30 minutes:
  `GET /api/apps/APP/scripts/SCRIPT/runs` (on disk)." Also say whether a run still running is listed there.

### 29. [nit] `POST /api/read/windows` "names no app", but the body requires `window | process | pid`
- **Fix:** "`windows` takes only `background?` and `args: {filter}`."

### 30. [nit] Response fields of `GET /api/providers/PROVIDER/status` aren't listed
- **Fix:** list them: `{installed, signed_in, account, host, ...}`, as in the `provider status` description.

### 31. [nit] `already_open`'s `user_desktop` key isn't explained
- **Fix:** "`user_desktop: true` when the engine runs on the user's desktop (only then can `use_open` work)."

### 32. [nit] Contradictory timings
- **Section:** LIMITATIONS > Speed ("Each command also needs the start of the exe, a few seconds") vs THE ENGINE and
  HOW IT WORKS (0.3 s, 0.7 s with the engine).
- **Fix:** keep one figure.

### 33. [nit] Release-test download block vs GET IT
- **Wrong:** RELEASE TESTS checks every line of SHA256SUMS without `Test-Path`, so it throws if the list names a file
  that wasn't downloaded. GET IT skips missing files. Neither says whether a name can carry `*` (binary-mode sha256sum).
- **Fix:** use the same loop in both, and say "lines are `HASH  NAME`".

### 34. [nit] `params` (`/api/runs`) vs `values` (`.../run`); `budget.seconds` (API) vs `--minutes` (CLI)
- **Fix:** add one sentence that maps the names, or accept both.

### 35. [nit] `--url` "not for `call` and `session`, which need none" vs "the same sessions as /api/sessions"
- **Fix:** say whether `call` goes through the engine (and which engine, when two data folders exist).

### 36. [nit] The helper keeps `$e` from the time it was defined
- **Fix:** read `engine.json` inside `api` (or in a `Get-Engine` function), so that a restarted engine on a new port is
  found. Add `-Raw -Encoding UTF8`.

### 37. [nit] Check states differ between `ui_wait` and Script checks
- **Section:** `ui_wait` lists `focused`, `visible`; Script checks don't.
- **Fix:** keep one list, and mark which ones Scripts accept.

---

**Counts:** blocker 9 (gaps 1-7, 9, 10), slows 19 (gaps 8 and 11-28; 11 is close to a blocker for safety), nit 9
(gaps 29-37). Total 37.
