# AGENT_MANUAL.md gaps, pass 3 (blockers, unsafe, examples that fail)

I read only AGENT_MANUAL.md and ran nothing. I planned A (Notepad++ over HTTP, once through a chat and once by hand) and B (vFlash) from it.

The plan works end to end with the manual as written. The items below are the places where an agent would be blocked, would act unsafely, or would copy an example that fails.

## 1. THE CONTRACT, Questions (`already_open` row); API REFERENCE, Sessions — unsafe
**Problem:** For a single-instance app such as vFlash, the manual tells the agent to send `new_instance: true` first, then check afterwards whether the start was handed over to the user's copy. By the time the agent checks, the start has already reached the user's vFlash on their screen. With an `open_project` line, the Project file is also passed into the user's copy, which may replace the Project they have open. The user's app is touched before the agent finds out.
**Fix text** (in the `already_open` row and in RULES 5): "For an app that allows one copy only (vFlash and other Vector tools: if you are not sure, assume it does), never answer `already_open` with `new_instance`. Stop, and ask the user to close their copy. Or, only if they say so, work in it: `use_open` with the engine on the user's desktop. Never pass a Project to an app that is open on the user's desktop."

## 2. WORKED EXAMPLE: NOTEPAD++ OVER HTTP, step 6 (`$answers`, `Send-Answered`) — unsafe
**Problem:** `$answers = @{ confirm = $true; new_instance = $true }` answers both questions ahead of time. This is the only helper the manual gives for repeating a request until the 409s are answered. An agent that reuses it for vFlash (as step 2 recommends for `api.ps1`) would:
- confirm the flash with no yes from the user;
- answer `new_instance` on a single-instance app (see item 1).
**Fix text:** Under the block, add: "`$answers` holds only what your task already answers. For an app that writes to a device, never put `confirm` (or `new_instance` for a single-instance app) into it ahead of time. Show the user the `danger` list from the 409, then add `confirm` for that one request only after their yes." Also start the example with `$answers = @{}` and add the two keys on a separate, commented line.

## 3. SCRIPTS, "A progress bar's scale" — unsafe (a second flash)
**Problem:** "read its `range_value` at the end once in a session" can only be done after a flash has finished. Followed literally, the agent flashes by hand in a session to learn the scale, and then flashes again when it runs the Script. The tree has no maximum value for the bar, so the end value cannot be learned any other way.
**Fix text:** "Never start a flash to learn the scale. Wait for an end signal that does not depend on it: a status or result text (`name_contains`), the progress bar `gone`, or the Start button `enabled` again. Use `range_at_least` only with a value the user gives you, or one read during a run the user already approved, by watching the tree (`POST /api/read/tree/watch`) beside that run."

## 4. API REFERENCE, Sessions (`timeout`, the 504) — unsafe
**Problem:** On a 504 the manual says "kill it, then attach again". It does not say that the action may already have been sent. After a 504 on a `ui_act` click on Start/Flash, the agent re-attaches and clicks again: a second flash.

There is also a trap with `call/ui_wait` (which RULES 7 recommends): with a `timeout` of 1800 it always gets a 504 at the request's default `timeout` of 300 s, and that sends the agent down the kill-and-re-attach path.
**Fix text:** "A 504 on a call that acts (`ui_act`, `ui_batch`, `ui_recipe_run`) may have been sent. Never send it again. Read the app (`POST /api/read/snapshot`; it says `does not answer` while the app is busy) and ask the user before anything else. To wait for a long action in a session, make repeated short `call/ui_wait` calls (each under your shell's timeout and under the request's `timeout`), never one long one."

## 5. API REFERENCE, The hidden desktop's apps; WORKED EXAMPLE step 8 — unsafe
**Problem:** Only force-closing is warned against. `POST /api/background/close @{}` with no `force` also closes every app uiagent started, "as a click on X would". If a flash is still running, a click on X can abort it. An agent whose shell timed out, and that then "cleans up" as in step 8, can break the ECU.
**Fix text** (in the route's text): "Before you close an app that writes to a device, even without `force`: `GET /api/operations` must list no `running` run on that app, and a read of the app must answer (not `does not answer`). Otherwise wait. Close only that app's pid, never all apps."

## 6. THE CONTRACT, Long operations ("Lost the id?") — unsafe (a second flash)
**Problem:** If the shell times out or dies while `POST .../scripts/SCRIPT/run` is in flight, the agent does not know whether the run started. The manual does not say whether the engine refuses a second run of the same Script or app while one is running. "Lost the id?" reads as a way to resume following a run, not as a check to make before sending the run again.
**Fix text:** "If the answer to a run request was lost, never send the request again until `GET /api/operations` (`kind: run`, this `app` and `title`) and `GET .../scripts/SCRIPT/runs` show that no run of it started since you sent it. A run that is `running` or already `done` is yours: follow it. Write the operation id to a file as soon as you have it." If the engine does refuse a second concurrent run, state that instead.

## 7. WORKED EXAMPLE: A CHAT OVER HTTP ("go on with steps 6 to 8") — example fails
**Problem:** The chat's message asks only for a Script that "opens a new tab and types `${text}`". That Script has no `path` Parameter and does not save. Step 6 sends `values.path`, which gets a 400 for an unknown Parameter, then checks that `test.txt` was written, which fails. The agent also has no route in this example to learn the Parameter names the chat chose.
**Fix text:** Change the message to: `'Make a Script that opens a new tab, types "${text}" and saves it with Save As to the path in the Parameter "path" (kind text). Try the steps on the app first.'` Then add: "Before step 6, read the Parameter names: `(api GET "/api/apps/$app/scripts/$sid/form").params.name`; if they differ, say so in the same chat."

## 8. WORKED EXAMPLE: NOTEPAD++ OVER HTTP, step 4 — example fails
**Problem:** When the user has Notepad++ open (the usual case on a work PC), the second `start` answers 409 `already_open`. `Check ($r.ok -and $r.result.started)` then stops with "Notepad++ started" and no hint at the cause. When the example is run again, the first `Check` fails too: "explore first" was already answered, so the question is not asked.
**Fix text:** Send the start through `Send-Answered` (define it in step 2, not step 6). Pass `new_instance = $true`; that is safe here because the profile starts a separate `-multiInst` copy with its own settings. Accept either answer from the first call: `Check ($r.asks -eq "explore_first" -or $r.ok) ...`.
