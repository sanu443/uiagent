# Addendum: steps as fast as the app (2026-12-17, later the same day)

Added on the user's request: a Script that saves a file in Notepad++, an app that never lags, must take about as long as
the app does, not many seconds. **Where this and [spec.md](spec.md) disagree, this wins**: the spec's "Out of scope: reading
less per step, or faster reads" and its "Already right: 0.25 s between two reads" no longer hold for Script steps.

## What was measured

The user's draft "Create hello.txt" (File > New, type, File > Save As..., file name, Save, wait, check) on an own
Notepad++ on a hidden desktop, at f72c306:

| | |
|---|---|
| The draft as written | Fails. `window "*new* - Notepad++*"` never matches (no wildcards in quoted names), so step 2 waits its whole 10 s. The same for `edit[label="File name:"]`: labels are kept without their colon |
| The user's own run (Studio) | 12.3 s: 10.99 s in step 2, waiting for a selector that can't match |
| `type` on a window | Reported ok. The characters went to the frame window, not to the editor: nothing typed |
| `set_value` on the dialog's file name | Reported ok. The dialog ignored it and saved `new 2.txt` in its current folder: a wrong file, silently |
| With selectors that match, and `type` for the file name | Passes: 4.0 s (median of 4) |

Where the 4.0 s go: whole-app reads 2.2 s, finding the main window through its whole menu tree 0.46 s, fixed pauses 1.25 s,
**the actions themselves 0.06 s**. Notepad++ needs about 0.45 s to open the dialog.

| What can be asked | Notepad++ | with Save As open |
|---|---|---|
| Whole read of the app (`app_root`) | 107 ms | 472 ms |
| Only the window needed, by its handle, same properties | 91 ms | 302-316 ms |
| Only the matching elements in it (`FindAll` with a condition) | 40 ms | 184 ms |
| `EnumWindows`: every window with title and enabled state | 0.02 ms | 0.1 ms |
| `menu_items` (all 517 items) to learn that a window has a menu | 578 ms | |
| `nativemenu.has_menu` | 0.02 ms | 0.02 ms |

## Decisions

1. **Ask the cheapest source that can tell**: Windows (window list, titles, enabled), then one window, then the whole app.
2. **The window list wakes a wait, the tree decides.** While a wait sleeps, it looks at the window list every ~20 ms and reads
   the tree at once when the list changed. Otherwise it reads as often as before. So an answer still always comes from the tree.
3. **One window is read when one is named.** If exactly one visible top-level window has the title that the selector's first
   step names, only that window is read, by its handle, at any app size. None or several: as today.
4. **A tree is used again when nothing was done since.** After a `wait`, `expect` or `read` step, the next step searches that
   step's tree first (at most 0.5 s old), and reads again if its target isn't there.
5. **Nothing is sent twice or earlier than today's rules allow**: the reaction wait (ticket 05) replaces the fixed pause after an
   action; until then the pause stays.
6. **A selector that can't match must not cost 10 s in silence**, and an action that had no effect must not say ok.
   Wildcards: `*` in the quoted name of a `window` step, anywhere but as its first character, stands for any text (then a
   leading `*` does too). Only for windows: names like `listitem "All files (*.*)"` stay literal, and `window "*new 1"` alone
   keeps meaning Notepad++'s mark for unsaved text.

Goal, checked in ticket 05: the working Script in **at most 2.0 s** (median of 5) on this PC, and the user's draft passes unchanged.
