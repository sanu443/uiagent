# Wait for the app, not for the clock

**Status:** ready-for-agent

**Read [speed.md](speed.md) too**: added later the same day, it comes first and wins where the two disagree.

Comes from a question of the user (2026-12-17): why are there fixed delays between actions, when the accessibility tree can
tell us that the app changed? Checked against the code, the docs and four probe runs the same day (evidence below).

**Baseline: the branch `http-api` (a65e664), not `main`.** The spec `disguised-controls` touches the same code and needs the
same wait (its "nothing changed" answer). It is [beside this one](../disguised-controls/spec.md). Whichever is built second
reuses the first one's wait.

This spec fixes the problems and the behavior wanted. How to build it is left open, except where a decision is written down.

## Problem Statement

Most of uiagent already waits for the app: it reads the tree again until the thing it needs is there, up to a timeout. In
four places it still guesses, and on a slow PC, or when the app works in the background, the guess is wrong.

**P1. A control that is there but not usable yet fails the step at once.** A Script step waits up to 10 s for its target to
*exist*. If the target exists but is disabled, the step fails in under 0.1 s. A `menu` step doesn't wait at all: a menu item
that is still disabled, or not there yet, fails at once. `ui_act` also refuses a disabled control at once. This is the normal
state of an app that is loading a project, validating a form or connecting to a device. The Script's error is also
misleading. It says no accessibility pattern could click the element and suggests the keyboard or the mouse, so an agent
repairing the Script looks in the wrong place.

**P2. `ui_act` can say "no visible change" when the change is still coming.** After an action it sleeps 0.3 s, reads the tree
once and reports. If the dialog opens after 1.5 s, the agent is told `ok` and "no visible change in the UI tree", and the
window it opened isn't listed or learned in the GUI map. The instructions tell the agent to trust this reply and not to look
again. The natural next move is to press the button a second time.

**P3. A Script can act on the old screen and still pass.** After each action the Script runner sleeps 0.25 s and goes on. If
the app is still showing the old screen and the next target also exists there (wizard pages with the same field, an editor
being replaced), the step acts on the wrong screen. In the probe every step was green and the value landed on the wrong
page. This is the worst of the four, because nobody is told.

**P4. Restarting an app on another Project waits 3 s and hopes it has closed.** On the user's desktop, Studio asks the app to
close, sleeps 3 s and starts it again, even if the old one is still closing or is asking about unsaved work. The same restart
on the hidden desktop already waits for the app to end.

## Solution

uiagent waits for what it needs to see, and the timeouts are only upper limits. A fast app is never slowed down by them.

- A step waits until its target can be used, not only until it exists. If time runs out, it says that the control was still
  disabled.
- `ui_act` reports as soon as something changed. It says "nothing changed" only after really watching for a while, and says
  for how long.
- A Script doesn't hurry on to its next action while the app has shown no reaction to the last one. If no reaction comes, the
  run says so on that step.
- A restart starts the app once the old one has ended, or says that it didn't end.

## User Stories

1. As an Operator, I want a Script to wait until a button becomes enabled, so that a slow load doesn't fail my run.
2. As an Operator, I want a Script to wait until a menu item becomes enabled, so that it works right after a project opens.
3. As an Operator on a slow PC, I want the Script that passed on the Author's fast PC to pass on mine, so that I can trust it.
4. As an Operator, I want a run never to type into the previous screen and then say it passed, so that my data is right.
5. As an Operator, I want to cancel a run during any of these waits, so that I am never stuck until a timeout.
6. As an Operator, I want my Scripts to take about as long as before on a fast PC, so that the safety costs me nothing.
7. As an Operator, I want Studio to start the app on my Project only after the old one has closed, so that it doesn't find the
   workspace in use.
8. As an Operator, I want to be told when the app didn't close because it asks something, so that I can answer it.
9. As an Author, I want a failed step to say "still disabled after 10 s", so that I fix the cause and not the selector.
10. As an Author, I want a step that saw no reaction to be marked in the run, so that I know where an `expect` is missing.
11. As an Author, I want a step's own `expect`, or a `wait` right after it, to decide, so that my explicit checks come first.
12. As an Author, I want the step's `timeout` to cover all of its waiting, so that there is only one number to set.
13. As an Author, I want my published Scripts to run unchanged, so that I don't have to edit them.
14. As an agent, I want `ui_act` to list a dialog that opens after a second or two, so that I can go on without another read.
15. As an agent, I want "nothing changed" to say how long it watched, so that I know how much to trust it.
16. As an agent, I want to be told to check before repeating an action that changed nothing, so that I don't do it twice.
17. As an agent, I want `ui_act` to wait for a control that is about to be enabled, so that I don't have to retry.
18. As an agent, I want `changes: false` to stay as fast as it is, so that I can skip the report when I don't need it.
19. As an agent, I want the window a late dialog opens to be learned in the GUI map, so that `ui_goto` knows the way next time.
20. As the user approving actions, I want no action to be sent twice because of waiting, so that one Approval is one action.
21. As a person flashing a device, I want a busy app to be waited for and never pressed again, so that a flash runs once.
22. As a maintainer, I want the waits tested on a fake clock, so that the tests are fast and don't depend on the PC.
23. As a maintainer, I want the rejected ideas written down, so that nobody tries them again without new evidence.

## Implementation Decisions

**For every wait**
- Waiting only reads. The action is sent once, as today, also when the app is busy.
- Waits read the tree again. UI Automation events are not used: they were measured and rejected (see "Already right").
- Waits use the step's or call's own timeout, can be cancelled in a Script run, and treat an unreadable or not-answering app as
  today.
- No new tool argument, step key or setting is needed. Selectors, saved Scripts and the HTTP API's `api` version stay.

**P1: usable, not only present**
- A Script's action step waits for its target to exist *and* be enabled, within the step's timeout. Steps that only look
  (`wait`, `expect`, `read`) don't change. A `check` or `uncheck` whose box already has the wanted state passes, as today.
- A Script's `menu` step waits, within the timeout, while the item is disabled, is missing, or the window has no menu yet.
- `ui_act` waits within its timeout for a disabled target or menu item to become enabled. A *missing* menu item still fails at
  once with the list of items there are, because for an agent it is usually a wrong name. `focus` and `close` keep working on
  disabled controls.
- When time runs out, the error says that the control was found but still disabled, and for how long. It doesn't suggest the
  keyboard or the mouse.
- Accepted cost: a step on a control that never becomes enabled now fails after its timeout, not at once.

**P2: an honest change report**
- With a change report, `ui_act` reads until the report would show a change, and answers then. If nothing changes it answers
  after a limit, 2 s by default, with wording that gives the time watched.
- With `expect`, the check decides how long to wait, and the change report describes the app after the check. There is no
  second wait.
- The first visible change ends the wait. It may not be the last one, and the docs say so: an agent that needs a certain result
  gives an `expect`. Waiting for the tree to settle was considered and left out. In all 21 dialog openings on Notepad++ and
  Eclipse, the first read already held the complete dialog.
- `changes: false` and a busy app answer as today.
- In a `ui_batch`, only the combined report at the end waits for a change. The steps in between follow P3.
- The model's instructions and the tool description say: when nothing changed, check or wait before repeating the action.

**P3: no acting on a screen that hasn't reacted**
- After an action, when the next thing is another action, the runner waits for a visible change instead of sleeping a fixed
  time. It goes on as soon as there is one. Without one it goes on after the same 2 s limit.
- It doesn't wait when the step has its own `expect`, or when the next step is a `wait` or `expect`. Those already wait for
  the right thing.
- A step that saw no change still passes, because some actions really change nothing visible. Its step event, the run record
  and the run log carry a mark saying so.
- This lowers the risk but can't remove it: another part of the window may change first. So the authoring guidance (the
  agent's prompt, the `add-script` skill, the manual) gets one rule: after an action that changes the screen, `wait` for
  something only the new screen has.
- **Speed is a condition.** The Eclipse, Excel and Notepad Scripts in the workspace must not take more than 10 % longer, as the
  median of 3 runs before and after. Reading the app is what costs time, so a read already made should be used again where it
  holds what the next step needs. If the condition can't be met, keep today's pause, ship the authoring rule and the rest of
  this spec, and write the measurement down in the limitations.

**P4: restart when closed**
- The restart on the user's desktop waits until the app's processes have ended, up to 20 s, as the hidden desktop's does. If
  they haven't ended, nothing is started and the answer says the app is still open and may be asking something. It is never
  killed by force.

**Documentation in the same change**
- The workflow, limitations, Studio and Practice guides; the manual; the test map; the instructions the model reads.
- New assumption: "An app's reaction to an action shows in its tree within 2 s". Status: holding for dialogs on Notepad++ and
  Eclipse, untested on vFlash and on a slow PC.

### Already right: leave alone

| What | Why it stays |
|---|---|
| Finding a target, `wait`, `expect`, `ui_wait`, `ui_verify`, `ui_goto` | Already read until it holds or time runs out |
| Exploration | Already waits for a change, then for two equal reads |
| 0.25 s between two reads in a wait | The read costs more than the pause on big apps: 3.5 s at 5,000 elements. On small ones (0.11 s a read on Notepad++) a shorter pause would save about 0.1 s per wait |
| UI Automation events as the signal | Measured 2026-12-16: the WinForms demo raised them in 10 of 10 changes, Notepad++ and Eclipse in none of 10. They can't replace reading |
| 0.25 s after each posted Enter, Tab or F-key | Excel drops the next character without it. Reading Excel's tree between keys costs far more, and no cheaper signal is known. It costs about 5 s in the Excel table Script |
| Writing a lost value again | Covers the Notepad case, where the new field is empty. P3 covers the cases it can't see |
| The Sandbox's settle time after a restart | Set per app in its profile, only used in Practice |

### Evidence: the probes of 2026-12-17

Run on this PC on a hidden desktop, with the baseline's code, while another test suite was also running.

A WinForms app made for the probe, which reacts 1.5 s after each press:

| Case | What happened |
|---|---|
| P2: `ui_act` click, a dialog opens late | Answered after 0.45 s: `ok`, "no visible change in the UI tree", nothing in `opened`. The dialog then appeared |
| P1: `ui_act` on a button enabled late | Refused after 0.06 s: "is disabled" |
| P1: Script, "Load", then click "Flash" (enabled late) | Failed after 0.06 s: "no UIA pattern could click this element … Try a keyboard shortcut, the native menu, or input policy 'mouse'" |
| P1: Script, "Load", then menu Tools > Run (enabled late) | Failed after 0.07 s: "'Run' is disabled" |
| P3: Script, fill "first", Next, fill "second" | All steps passed. The app received "second" for page 1, and page 2 kept its default |

Real apps, for balance:

| Case | What happened |
|---|---|
| Notepad++, 3 dialogs, 3 times each | `ui_act` listed the dialog 9 of 9 times, reply in 0.6 to 1.1 s |
| Eclipse, 4 dialogs, 3 times each | 12 of 12, reply in about 1 s |
| Eclipse, New Java Project: name, then Finish | 4 of 4 worked, 2 with `ui_act` and 2 as a Script without `expect` |

So these problems don't show when a fast PC opens a dialog. Eclipse's Finish was also covered partly by luck: the click call
itself doesn't return while Eclipse works, so uiagent waited without meaning to. Menu commands and keys are posted and never
wait like that, and neither does an app that works in the background.

Seen earlier in real use: Windows 11 Notepad lost a write for about 0.5 s after a new tab (2026-12-16), and Excel lost an F12
sent right after a ribbon click (2026-12-15). Both are the P3 kind.

Not tested: vFlash, a slow PC, and P4, which was only read in the code.

## Testing Decisions

- Good tests here say what the caller sees: what was sent to the app and how many times, what the reply or the run says, and
  how much (fake) time passed. They don't check how often the tree was read or which function slept, except where a test
  already guards the number of reads of a step.
- **Two seams, both existing, no new one:**
  - *A Script run on the fake app*, which has a fake clock. The fake app learns to react late: a dialog, a page, or an enabled
    flag that changes some fake seconds after the press. It covers P1, P3, cancelling, and the mark in the step event. Prior
    art: the long-step tests (a flash that takes minutes) and the runner step tests.
  - *`Session.act` on faked tree reads*, for P1 and P2. Prior art: the busy-action tests and the tests for reads that fail right
    after an action.
- P4 is tested where Studio's Project tests already replace the process calls.
- Each problem's test must fail on the baseline first. The probe's table gives the cases.
- Also covered: an app that reacts at once isn't slowed down; an action that changes nothing is sent once and marked; a target
  that never gets enabled fails with the new words; a busy app is still not pressed again.
- One integration test on the hidden desktop repeats the probe's cases on the WinForms demo, which gets an option to react late.
- Several unit tests replace or zero today's fixed pause. They must keep testing the same thing and not just pass because nothing
  waits any more.
- Speed: the existing measuring harness, plus the workspace Scripts, before and after.

## Out of Scope

- Reading less per step, or faster reads. Done as far as it was worth it in `http-api` ticket 10.
- UI Automation events, unless someone has new evidence for Win32 and SWT apps.
- Guessing from loading texts, progress bars or the mouse cursor whether an app is busy.
- Changing the default timeouts, or a speed setting per PC. A step's `timeout` already does this.
- A signal to replace the pause between posted keys.
- Adding `expect` steps to existing Scripts automatically.

## Further Notes

- Suggested order: P1 (small, clear gain, and the likeliest to matter on vFlash), P2, P4, then P3, which depends on its speed
  condition. P1, P2 and P4 don't depend on each other. P3 uses P2's way of seeing a change.
- The 2 s limit is a judgment, not a measurement. It is longer than the 1.5 s of the probe and short enough for an action that
  changes nothing. Check it on vFlash before relying on it there.
