# 0006: A Script step asks the cheapest source that can tell

Status: accepted, 2026-12-17. Spec: [.scratch/wait-for-the-app/speed.md](../../.scratch/wait-for-the-app/speed.md), decisions 1 to 5.
Numbers and limits: [../limitations.md](../limitations.md), "Speed and turns".

## Context

A Script that saves a file in Notepad++, an app that never lags, took 4 s. The actions themselves took 0.06 s; the rest was
uiagent's: reads of the whole app (2.2 s), listing the whole menu to learn which window has one (0.5 s), fixed pauses (1.25 s).

| What can be asked (Notepad++) | main window only | with Save As open |
|---|---|---|
| Windows' list of the app's windows: title, enabled | 0.02 ms | 0.1 ms |
| Has this window a menu bar with items | 0.02 ms | 0.02 ms |
| Does the app answer a message | well under 1 ms | |
| One window by its handle, the same properties | 91 ms | 302-316 ms |
| The whole app | 107 ms | 472 ms |
| Every menu item (517) | 578 ms | |

## Decision

1. **Cheapest first**: Windows (window list, menu bar, "does it answer"), then one window, then the whole app.
2. **The window list wakes, the tree decides.** A wait that sleeps looks at the window list every 20 ms and reads the tree at once
   when it changed; else it reads as often as before (0.25 s). No step passes or fails on the list. A window that a step names and
   Windows doesn't list yet gets up to one poll (0.25 s) to come before the first read: a read begun while the app opens it blocks
   until the app is done.
3. **One window is read when one is named**: exactly one visible top-level window has the title, and no window inside another one
   has it too. It is read by its handle at any app size. None or several: UIA finds them (big apps) or the app is read whole.
4. **A tree serves the next step when nothing was done since**: after a `wait`, `expect` or `read`, for 0.5 s, while the window list
   is the same and the app answers. It can only let a step go on, never fail one: without the target the app is read again at once.
   A file dialog's name that was read back counts as nothing done for the next action's search, not for a check, nor as the tree that action's
   reaction is compared with.
5. **The choice is the Backend's to offer**: `window_list`, `has_menu`, `answering`, `window_enabled(hwnd)` and `click(node, shown)` are optional. Without them the Runner does
   what it did before.

## Why

- The list costs nothing and asks the app nothing, so it can be looked at 50 times a second, also while the app is busy.
- It can't say what a window shows, and a window is listed before its controls exist. So it must not decide.
- A stale tree is safe only if it can't be believed against the app. Hence the rule that it never fails a step, and the check that
  the app answers (an action sent to a hung app would block where a new read would have waited).

## Rejected

- **UIA change events as the wake-up**: Notepad++ and Eclipse raised none in 10 of 10 changes (limitations, measured 2026-12-16).
- **Reading only the matching elements (`FindAll` with a condition)**: 40 ms instead of 91, 184 instead of 302. It would be a second
  matcher beside `selector.py` (labels, wildcards, pseudos) that has to agree with it for ever, and a failed step needs the tree
  for its report anyway.
- **Fewer properties**: 53 ms instead of 90, 201 instead of 302, for trees that lack the value, state or patterns the next step
  needs.
- **A fixed pause after an action** (0.25 s, dropped by wait-for-the-app ticket 05): too short for a page that turns late, wasted on an
  app that reacted at once. The window list, then a read that the next step uses, tell which it is.
- **A shorter poll**: each read costs the app more than the pause; on 5,000 elements a read takes 3.5 s.
- **Letting the window list alone answer `wait window "X"`**: the dialog would be "there" before its fields are.

## Consequences

- Same Script, same PC, other work running on it: 4.45 s before, 2.65 s after (medians of 5, one after the other); see the
  limitations for each step, Eclipse and Excel.
- One thing is not seen: an element of type Window *without a window handle* that has the very title of a top-level window. A
  whole read would give both, the Script now gets the top-level one.
- What comes next uses the same two calls: `Runner.windows()` before an action and `Runner.changed(seen, seconds)` after it.
