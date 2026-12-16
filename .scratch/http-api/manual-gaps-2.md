# AGENT_MANUAL.md gaps, round 2 (work-PC agent walk-through over the HTTP API)

Source read: only `AGENT_MANUAL.md` (3056 lines). Nothing was run.

## The plan as walked

**A. Notepad++, by hand (sessions).** THE ENGINE: `engine start --background --json`, then `engine.json` -> `url`. THE CONTRACT: paste the
`api` helper. WORKED EXAMPLE OVER HTTP 3: `POST /api/apps {name, exe, process, window}` -> `.id`; `POST /api/apps/APP/profile
{profile: {new_instance, own_settings_files}}`; `POST /api/apps/APP/projects {path, playground: true}`. 4: `POST /api/sessions/npp/start`
-> 409 `explore_first`, again with `explore: false`; `call/ui_snapshot`, `call/ui_act` (`menu`, `type`, `click`), `call/ui_find`;
`DELETE /api/sessions/npp`; `POST /api/background/close`. 5: `POST /api/apps/APP/scripts {script}` -> `id`, `revision`. 6:
`POST .../scripts/SCRIPT/run {test: true, values, wait: false}`, questions answered by `answer_with` (`confirm`, `new_instance`);
poll `GET /api/operations/ID/events?after=N&follow=0`, then `GET /api/operations/ID` `.result.ok`. 7: `POST .../publish {}`,
`POST .../run {published: true, values, wait: false}`, `.result.outputs.title`, `GET .../runs/RUN`, check the file. 8: `POST /api/background/close`.

**A. Notepad++, by chat.** `GET /api/providers/claude/status` (`signed_in`); `POST /api/settings {provider}`; `POST
/api/apps/APP/explore-first {answer: "no"}` (chats don't ask); `POST /api/apps/APP/chats {project, provider, background}`; `POST
/api/apps/APP/chat {chat_id, message, wait: false}` -> `{id}`; poll the operation; `GET /api/apps/APP/approvals?chat=CHAT` while it
runs; `result.script.id`; then Test run, publish and run as in A by hand.

**B. vFlash.** `GET /api/programs?q=vflash` -> `exe`, `process`, `window`; `POST /api/apps`; `POST .../profile` with `deny`,
`open_project` (`${project}` = `.vflashpack`), maybe `shares_user_settings`; `POST .../projects {path: copy.vflashpack, playground:
true}`; read-only first: `POST /api/read/snapshot|menu {process, background: true}`; optional Survey: `POST .../explore {mode:
survey, budget}` -> `GET .../jobs/JOB` -> `POST .../jobs/JOB/start`; session: `POST /api/sessions/vf/start` (409 `explore_first`,
`no_playground` -> `confirm_real`, `already_open` -> ask the user to close theirs, single instance); try every step up to the
dangerous one with `call/ui_act`; Script with `optional` dialog step, `"danger"` on Start, `wait` `range_at_least` `timeout: 1800`,
`read` of the status; save; `.../run {test: true, confirm, wait: false}` only with the user's yes; save the operation id to a file;
poll one short call at a time; hung app: 504 -> `POST /api/sessions/NAME/kill`; in a run: `wait` keeps trying, `POST
/api/operations/ID/cancel`; `POST /api/background/close {pids, force}`.

## Gaps

### 1. Approvals / Chats / EXPLORATION: a playground chat may press "Start flashing" without asking — **blocker**
- **Problem.** A CONVERSATION BY ID, Approvals: only "a Project that is not the playground" needs the user's yes. For vFlash the
  playground is a copy of a `.vflashpack`, but the ECU on the bench is real. The manual never says whether profile `deny`, a step's
  `danger`, or a Screen card's danger mark stops a chat's agent in sandbox mode. As far as the manual shows, `deny` applies to
  Exploration only.
- **Why it matters.** If you follow THE WHOLE FLOW (`chat new --playground`) on vFlash, the agent may write to hardware with no
  question asked.
- **Fix.** Under Approvals add: "The playground makes actions free *in the app*, not on devices it is connected to. For an app
  that writes to a device (vFlash), [state the real behaviour: e.g. `deny` in profile.json and Screen-card dangers also need an
  Approval in sandbox mode / or: they don't]. Until then, start such a chat with `tools` that read only (`GET /api/tools`, `kind:
  read`), or on a Project that is not the playground, so every action that changes the app waits for the user." Repeat this in
  RULES 6.

### 2. SCRIPTS, a long busy action: what a `click` does when its handler blocks the app — **blocker**
- **Problem.** The manual covers a `wait` on a busy app, but not the action that starts the busy work. If vFlash's Start button
  runs the flash synchronously, does `click` (Invoke) return at once, fail with `does not answer` / a UIA timeout (10 s), or
  hang? If it fails, the run is reported failed while the flash goes on.
- **Why it matters.** A false "failed" on a dangerous step invites a second run, which means a second flash.
- **Fix.** Add to SCRIPTS: "An action whose app stops answering right after it was taken is [ok / reported as ... with `found:
  does not answer`]. Never run a Script with a dangerous step again after a failure until you have read the app (`/api/read/snapshot`)
  and asked the user. Use `"changes": false`-like behaviour on such a step: [state the key, if any]." Also state the result of
  `ui_act click` in a session in the same case.

### 3. THE ENGINE vs API REFERENCE, Chats: does a chat have `background`? — **slows**
- **Problem.** THE ENGINE says "Script runs, Test runs, chats and Explorations started over HTTP have no `background` field".
  But `POST /api/apps/APP/chats` takes `background?` ("works on the engine's hidden desktop"), and so do the chat example and
  `chat new --background`.
- **Fix.** Pick one statement. For example, in THE ENGINE: "...have no `background` field, except a chat's `background`, which
  only [what it does on an engine on the user's desktop]."

### 4. API REFERENCE, Chats: no HTTP walk-through, and the answer of `POST .../chats` is unclear — **slows**
- **Problem.** WHAT TO READ sends "have an LLM chat write it" to Chats and THE WHOLE FLOW, but THE WHOLE FLOW is command-line only.
  `POST /api/apps/APP/chats` answers "the chat". Is the id `.id`? The command-line JSON wraps it (`{"ok": true, "chat": {"id": ...}}`).
- **Fix.** Add a short "WORKED EXAMPLE: A CHAT OVER HTTP":
  `$c = (api POST "/api/apps/$app/chats" @{provider="claude"; project=$play; background=$true}).id`;
  `$t = api POST "/api/apps/$app/chat" @{chat_id=$c; message=$m; wait=$false}`; poll `$t.id`; while it runs, check
  `approvals?chat=$c`; `$sid = $op.result.script.id`; then steps 6 and 7. Also say "the chat object `{id, ...}`, not wrapped".

### 5. THE CONTRACT / WORKED EXAMPLE OVER HTTP: the helpers don't survive a shell that is replaced — **slows**
- **Problem.** "Keep its id in a file, if your shell may be replaced", but `api`, `Check` and `Wait-Operation` are functions that
  must be pasted again in every new shell. `Wait-Operation` also loops until the run ends in one call, which goes against "never
  wait in one request". With a 2-minute tool timeout and a 20-minute flash, the example as written gets killed.
- **Fix.** "Save the helper once: `Set-Content -Encoding utf8 $env:LOCALAPPDATA\uiagent\api.ps1 '<helper>'`, then
  `. $env:LOCALAPPDATA\uiagent\api.ps1` at the start of each call." Add a one-shot poll:
  `function Poll-Operation($id, $stateFile) { $n = [int](Get-Content $stateFile -EA 0); $g = api GET "/api/operations/$id/events?after=$n&follow=0"; Set-Content $stateFile $g.next; $g }`.

### 6. THE ENGINE: does the engine outlive the shell or agent process that started it? What happens to a run if the engine stops? — **slows**
- **Problem.** Long operations rely on the engine living on after your shell is killed. The manual never says that `engine start`
  detaches, for example from a job object the agent's tool runs in. Chat turns have `interrupted`, but nothing is said about a
  Script run when the engine stops mid-run: its state, its record, and whether the app keeps going.
- **Fix.** In THE ENGINE add: "`engine start` detaches: the engine runs on after the shell, and after the program that ran the
  shell, ends. If the engine stops during a run, the run's record [is / is not] written with `failed`/`interrupted`. The app goes on
  with what it was doing (a flash is not stopped)."

### 7. Long operations: `last` during a 20-minute `wait`, and watching progress — **slows**
- **Problem.** "`last`: its newest event (the step it is at)". But `step` events carry `ok` and `seconds`, so they come after a step
  ends. During the flash `last` is the step before it. No progress event exists, and the manual doesn't say whether
  `/api/read/...` on the same app is allowed while a run drives it.
- **Fix.** Either state "a `step` event comes when a step ends; `GET /api/operations/ID` `.last` is then the step before the running
  one", or add a `step_start {index, text}` event. Add: "To see a progress bar during a run, read it with `POST /api/read/find
  {process, background: true, args: {selector: 'progressbar'}}`; reads may run beside a run." (if true)

### 8. RULES 6 / SCRIPTS: testing a hardware Script without its dangerous step — **slows**
- **Problem.** A Test run (`test: true`) runs every step, the flash included. Rule 6 says "try every step before it in a session
  (`call/ui_act`, `ui_batch`)". But `ui_batch`'s step format (`do: ACTION | wait | expect | sleep`) is not said to accept a
  Script's steps (`menu`, `read`, `optional`, `timeout`, `range_at_least`, `${param}`). There is also no "run up to step N".
- **Fix.** "`ui_batch` takes a Script's `steps` unchanged, with `params` given as `{...}` [or: these keys differ: ...]. To try a
  Script without its dangerous step, send `steps[0..N-1]` to `POST /api/sessions/NAME/call/ui_batch`." Or add `until` to `.../run`.

### 9. THE CONTRACT, `project_open`: how uiagent knows which Project an app shows — **slows**
- **Problem.** "The app shows another or an unknown Project". The manual never says how this is detected (window title? the App
  Model's open-Project Capability? only an instance uiagent started?). For vFlash it may be "unknown" on every run, and the agent
  can't tell which `switch` is safe (`restart` loses unsaved work).
- **Fix.** "A Project counts as shown when uiagent started the app on it (open_project/new_instance) or the App Model has an
  open-Project Capability; otherwise it is unknown and every run on another Project asks `project_open`. `here` is right when you
  opened it yourself in the same session."

### 10. API REFERENCE, Sessions `start`: no Project — **slows**
- **Problem.** `start` takes `app`, `new_instance`, `explore`; `open_project` is used only by runs, chats and Explorations. You can't
  explore vFlash on a given `.vflashpack` in a session except by `attach` with your own `launch`, or File > Open by hand. The manual
  doesn't say so.
- **Fix.** "To try steps on a Project, `attach` with `launch: [exe, path]` (the profile's `open_project` filled in by hand), or
  [a `project` arg of `start` if one exists]."

### 11. EXPLORATION: "read the plan's screens before you start it", and the reach of `deny` — **slows**
- **Problem.** A Survey plan has no screens until it runs. The job fields (`estimate`, `line`, `report`) don't list what it will open.
  The manual also never says that `deny` acts on Exploration only (not sessions, runs or chats).
- **Fix.** Replace the sentence with "read the plan's `estimate` and, after a short first Survey (`budget.actions` 5), its report's
  screens". Add: "`deny` is for Exploration only; sessions, chats and Scripts are not stopped by it."

### 12. MCP TOOLS / COMMAND REFERENCE `ui_note_screen --danger JSON`: format unknown — **slows**
- **Problem.** The `danger` question also fires for "an action on a control the App Model's Screen cards mark", but the manual never
  shows how to mark one (the JSON of `danger`, `fields`, `constraints`).
- **Fix.** Give an example: `{"screen": "Flash", "danger": [{"control": "button \"Start\"", "why": "writes to the ECU"}]}` (the real shape).

### 13. THE CONTRACT end / SCRIPTS: the Python `Session` used for branching is not documented — **slows**
- **Problem.** "More branching than that: a Python Script". The manual names `attach`, `snapshot`, `act` and `expect`, but gives no
  signatures or example. It also doesn't say whether Python Scripts ask `danger`, or that they can't be published.
- **Fix.** Add a 10-line example: `s = Session(); s.attach(process="vflash.exe"); s.act("click", target='button "Start"');
  s.expect([{"target": "progressbar", "range_at_least": 100}], timeout=1800)`. Add: "Python Scripts have no revisions,
  publish or `danger` question."

### 14. COMMON FAILURES "does not answer" -> force close: no warning for a device in progress — **slows**
- **Problem.** The fix given is `background/close {force: true}`. Killing vFlash during a flash can leave an ECU half-written. A
  single-instance app handed over to the user's desktop can't be closed at all (RULES 5).
- **Fix.** "Never force-close an app that writes to a device while it may be writing; ask the user. An app on the user's desktop is
  theirs: tell them, don't close it."

### 15. API REFERENCE `POST /api/runs`: what `target: APP/SCRIPT` resolves to — **slows**
- **Problem.** "`APP/SCRIPT` of the workspace": the workspace in the exe (`notepad-plus-plus/new-tab`) or `--workspace`. The manual
  doesn't say whether a Script saved through `POST /api/apps/APP/scripts` (Studio store) is found there. RULES 6 offers this route as
  the one without the `danger` question.
- **Fix.** "`target` `APP/SCRIPT` is a Script of `UIAGENT_WORKSPACE` or the bundled workspace, not of Studio's store; run a saved
  Script with `.../scripts/SCRIPT/run`, or export it and use `run-script`." (or the opposite, if true)

### 16. THE CONTRACT helper example: `scripts/new-tab/run` on a freshly registered app — **nit**
- **Problem.** The app was just registered, so it has no Script `new-tab`. As written the call gets a 404 and the `$r.asks` line
  never fires.
- **Fix.** Use `$sid` from a saved Script, or say "(a Script saved earlier)".

### 17. THE CONTRACT `already_open`: detecting a single-instance hand-over — **nit**
- **Problem.** "An app that allows one copy only (many Vector tools) hands a second start over". The manual doesn't say how the
  agent can tell this happened.
- **Fix.** "After `new_instance: true`, `GET /api/background` lists no new pid and `/api/read/windows` (no `background`) shows the
  window on the user's desktop: then stop and ask the user to close theirs."

### 18. Sessions bullet vs THE CONTRACT: where `new_instance` goes — **nit**
- **Problem.** Sessions puts "**inside `args`**" in bold. THE CONTRACT says inside `args` or at the top level.
- **Fix.** Make the bullet say "inside `args` (or at the top level)".

### 19. RULES 2 vs WORKED EXAMPLE OVER HTTP: selectors that were never tried — **nit**
- **Problem.** Step 4 tries only Save As, `File name:` and Cancel. The Script also uses `window[name~="^new [0-9]+ - Notepad"]`, `button
  "Save"`, `window "Confirm Save As"` and the read target, none of them tried.
- **Fix.** Add one line: "The other selectors come from the command-line worked example; on a new app, try each one first."

### 20. SCRIPTS `range_at_least: 100`: the bar's scale — **nit**
- **Problem.** The example assumes 0 to 100. The tree gives `range_value` only, with no min or max, and some bars reset or vanish at the end.
- **Fix.** "Read `range_value` at the end once in a session; if the bar disappears at the end, `wait` `state: gone`, or a status text."

### 21. THE CONTRACT helper, PowerShell 5.1: arrays built in a pipeline — **nit**
- **Problem.** In 5.1, `ConvertTo-Json` writes an array that came out of a pipeline (`@($x | ...)`) as `{"value": [...], "Count": n}`.
  Steps built in PowerShell rather than from a here-string then break.
- **Fix.** Add `Remove-TypeData System.Array -ErrorAction SilentlyContinue` (5.1 only) to the helper, with a comment.

### 22. GET IT: the download block ignores failures — **nit**
- **Problem.** The exit code of `curl.exe` is not checked, and a missing file skips its hash check (`Test-Path`). `_internal` is
  removed before `tar` succeeds.
- **Fix.** Add `if ($LASTEXITCODE) { throw "download of $f failed" }` after each curl, and unpack into a temporary folder before replacing.

### 23. API REFERENCE, Projects: the id, and the import job — **nit**
- **Problem.** The manual doesn't say how a Project's id is made (`project = "play"` in the chat example). That the import job fails
  harmlessly when the app is closed is said only in the command-line part.
- **Fix.** "Its id is made from `name` (default: the folder or file name) as in THE CONTRACT. With the app closed its job fails; no harm."

### 24. Intro vs LIMITATIONS, Speed — **nit**
- **Problem.** The intro says "every step costs milliseconds plus the app's own time". LIMITATIONS says "a step 1 to 4 seconds".
- **Fix.** Make them agree ("the API adds milliseconds; a step itself is 1 to 4 s on most apps").

### 25. The `danger` question: confirm all or nothing; `index` base — **nit**
- **Problem.** `confirm: true` confirms every listed step. The manual doesn't say whether `index` is 0-based or 1-based.
- **Fix.** State both: "`confirm` covers every listed step; `index` is 1-based as in the run's steps".

### 26. Apps route example vs worked example: the app id collides — **nit**
- **Problem.** `POST /api/apps @{name = "Notepad"; ...}` takes the id `notepad`. A later "Notepad++" then gets `notepad-2`, and the worked
  example's `Check ($app -eq "notepad")` fails. The bundled id `notepad-plus-plus` adds to the confusion.
- **Fix.** Use `id = "npp"` in the worked example, or check `$app` without a fixed value.

### 27. Step-list Scripts, publish: `needs_passing_run` is not explained — **nit**
- **Problem.** For a hardware Script that was never Test-run, the manual doesn't say whether your own Script can be published
  without a passing run.
- **Fix.** "Your own Script publishes without a run; `needs_passing_run` is true only after an agent's repair."

### 28. A session and a run on the same app at once — **nit**
- **Problem.** The worked example ends its session before the run without saying whether this is required.
- **Fix.** "End sessions on the app (`DELETE /api/sessions/NAME`) before a run: [two drivers may collide / reads are fine]."

## Counts
blocker 2 (1, 2) · slows 13 (3–15) · nit 13 (16–28)
