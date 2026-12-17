# Disguised controls: clicking what the app doesn't say is clickable

**Status:** ready-for-agent

Comes from the grilling session of 2026-12-17 (all recommendations accepted) and a probe run the same day (below).
First case: the start page of Vector vFlash 10 SP3.

**Baseline: the branch `http-api`, not `main`.** `main` and its uncommitted files are older. The release `test-latest` was
built from `exe-blackbox-tests` (72b7a98), which has one commit `http-api` lacks (publishing the release tests). Bring that
commit in before publishing from `http-api`.

## Problem Statement

On vFlash's start page I can see "New ..." and "Open ..." and click them with the mouse. uiagent can't. It reports that no
accessibility pattern could click the element, and the agent takes both for captions.

The app describes them wrongly: control type Text, legacy role "static text", an empty default action, no Invoke. They are
most likely WinForms Labels with a click handler (inferred, not confirmed on vFlash). Any WinForms app can do the same, so
this is not only about vFlash.

## Solution

When no accessibility action can click an element that is its own window, uiagent sends that window a left click as window
messages. The mouse doesn't move and the keyboard focus stays where it is. If another window covers the control, uiagent
first brings the app's window to the front without activating it, because WinForms ignores the click otherwise.

uiagent then says which method it used and whether anything changed on screen. Once such a click has changed something, the
control is remembered for that app and shown as clickable from then on.

Until this ships, File > New and File > Open in vFlash's menu bar are the way in. The code that opens such app-drawn menus is
already in the release `test-latest` of 2026-12-17. Not yet confirmed on vFlash.

## User Stories

1. As an Operator, I want a Script to click "Open ..." on vFlash's start page, so that my workflow starts without me.
2. As an Operator, I want my mouse and keyboard focus left alone during that click, so that I can keep working.
3. As an Operator, I want the click to work when another window covers the app, so that I don't have to arrange windows.
4. As an Operator, I want the click to work when the app is minimized, so that a run doesn't depend on how I left it.
5. As an Operator, I want the click to work on a parked window and in a Background run, so that the app can stay out of sight.
6. As an Operator, I want a Script step to fail when its click changed nothing, so that a run never passes by doing nothing.
7. As an Author, I want to click a Disguised control with the ordinary `click` step, so that I need no special step kind.
8. As an Author, I want a Script that already clicks proper buttons to behave exactly as before, so that nothing I published breaks.
9. As an Author, I want a `click` step's own `expect` to decide success when it has one, so that slow or invisible effects can be checked properly.
10. As an agent, I want the result to name the method `message:click`, so that I know the app never declared the control clickable.
11. As an agent, I want to be told "message click sent, nothing changed", so that I try another way instead of assuming success.
12. As an agent, I want guidance that a text reading like a command can be clicked, so that I try "Open ..." without being told.
13. As an agent, I want controls that proved clickable to be marked in later snapshots, so that I don't rediscover them.
14. As an agent, I want plain captions left unmarked, so that the snapshot doesn't send me clicking on labels.
15. As an agent, I want a clear refusal when a dialog is blocking the window, so that I deal with the dialog first.
16. As an agent, I want a clear refusal when the element has no window of its own, so that I know why a message click wasn't tried.
17. As the user approving actions in a chat, I want a message click to pass the same safety gate as any click, so that "Flash" or "Erase" still asks me.
18. As the owner of a work PC limited to `no-input`, I want this click allowed there, so that the fix works where vFlash is.
19. As a maintainer, I want the run log to show the method, so that a failure report from work tells me what was tried.
20. As a maintainer, I want the limits written down, so that I don't promise this for WPF, Electron or canvas apps.
21. As a maintainer, I want Surveys to leave Disguised controls alone, so that Exploration never clicks something of unknown effect.

## Implementation Decisions

**The message click**
- A new small module beside the headless typing one owns it: given a node, send the click or refuse with a reason. It uses an
  injectable Windows layer, as typing and context menus already do.
- `click` tries it after every accessibility action has failed or none exists, and before the physical mouse. This order also
  holds under the `mouse` policy.
- It belongs to the `no-input` policy. No new policy level.
- It is tried only on an element that has its own window handle, whose rectangle matches that window's. The click never goes to
  an ancestor's window: a wrong position there could press something else.
- The message is left button down, then up, at the centre of the window's client area. Coordinates are computed in the target
  window's DPI context.
- It doesn't replace an accessibility action that reported "busy": that click was already sent.

**Before sending** (nothing is sent until all checks pass: a covered label still receives the mouse-down)
- The app's top-level window is disabled, as behind a modal dialog: refuse and name the dialog. A posted message would get
  through where a user's click could not.
- The window is minimized: show it without activating it.
- The window at the click point is not the control: bring the top-level window to the front without activating it, then check
  again. Still not the control: refuse, saying it is covered.
- The window is not sent back behind the others afterwards. It stays in front, unfocused.

**What the caller gets**
- Method `message:click`. Session results add a note when the tree didn't change: "message click sent, nothing changed".
- In a Script, a `click` step that used a message click fails if nothing changes within the step's timeout, unless the step has
  its own `expect`, which then decides.
- Both Backends (native client and the .NET bridge) behave the same. The bridge posts from the Python side, as for typing.

**Remembering**
- When a message click changed the tree, the GUI map records on that screen that the control is clickable by message.
- Later snapshots and the map's control list mark it with a `{clickable}` flag. Its role stays `text`, because a snapshot line is
  also a valid selector and existing selectors must keep matching.
- Failing to read or write the map never makes an action fail.
- Surveys and the Frontier don't use this mark.

**Words the model reads**
- One line in the MCP instructions, the click tool's description and the agent manual: a text that reads like a command
  ("Open ...", "New ...") may be clickable, so try `click` on it and check what changed.

**Documentation in the same change**
- Glossary: "**Disguised control**: a control the app reacts to as clickable while its accessibility entry says it isn't (a text
  or pane with no action). _Avoid_: hidden control, which means one missing from the tree entirely."
- Assumptions, new A18: "Every clickable control says it is clickable". Status: broken, mitigated. Evidence: vFlash's start page,
  and the probe below. (A17 is taken on the baseline.)
- Limitations: this fix and its limits; controls missing from the tree as an open point; the rejected workarounds with reasons;
  the other problems listed in the handoff of 2026-12-16 as open and unverified.
- File map and test map.

### Evidence: the probe of 2026-12-17

A WinForms form with a Label ("Open ...", with click handlers) in a Panel, on this PC. uiagent's snapshot showed the Label the
way Accessibility Insights showed vFlash's: role text, only the legacy pattern, no default action, its own window handle.
Posted button down and up gave:

| Situation | Click handler ran | Mouse moved or foreground changed |
|---|---|---|
| Visible | yes | no |
| Covered by another window | **no** (only mouse-down and mouse-up) | no |
| Raised without activation | yes | no |
| Parked off-screen | yes | no |
| Minimized | **no** (only mouse-down and mouse-up) | no |
| Restored without activation, still covered | **no** | no |

Not tested: vFlash itself, a hidden desktop (Background run), display scaling above 100 %, a locked session.

## Testing Decisions

Good tests here check what a user would see: the app reacted, the mouse didn't move, the foreground window is the same, the
result names the method. They don't check which Windows calls were made, except that nothing was sent when a click is refused.

Three existing seams, no new one:

1. **`Session.act` on the WinForms demo app** (the desktop integration tests): the main seam. The fixture gains a Label with a
   click handler, a plain caption and an app-drawn MenuStrip. Cases: visible, covered, minimized, parked, behind a modal dialog,
   caption (nothing changed), mark shown after success. Prior art: the demo app tests, which already check the cursor.
   The fixture must keep its native menu for the tests that use it, so the MenuStrip may need a switch or a second form.
2. **The fake Windows layer** in unit tests: order of attempts, every refusal, nothing sent on refusal, policy and cap. Prior art:
   the typing and context menu tests.
3. **The Script run on the fake app**: a message click that changes nothing fails the step, and an `expect` overrides that. Prior
   art: the Runner step tests.

One black-box check on the built exe in a Background run, since that situation is unproven. Prior art: the black-box Script tests.

Last, by hand or by the work PC's agent: "Open ..." on vFlash's start page, and File > Open through the menu bar. vFlash isn't on
the home PC, so this is the only proof for the original problem.

## Out of Scope

- Controls missing from the tree entirely: walking the keyboard focus, comparing with OCR.
- Double, right and drag clicks as messages.
- Clicks sent to a parent window by position (WPF, Electron and canvas controls have no window of their own).
- Rejected for now: code injected into the app (.NET reflection; security software is likely to block it), OCR or OmniParser
  (dependencies: pywinauto is the only one allowed), running the app in a VM (IT policy).
- The performance and functionality lists (P1–P6, F1–F10) in the handoff of 2026-12-16.
- Driving vFlash through its automation API. Still the better route for flashing itself; see the `vflash/` area.

## Further Notes

- Decided while writing this spec, not in the grilling: bringing a covered window to the front without focus, refusing behind a
  modal dialog, failing a Script step whose message click changed nothing, and a `{clickable}` flag instead of showing the control
  as a button.
- A posted message can't reach an app running as administrator from a normal uiagent (B2 in the limitations).
- If vFlash ignores the click, the first things to collect are the control's class name and framework, which were not captured.
