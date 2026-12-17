# Workflow: how a request flows through uiagent

Read this to understand the loop the model runs, and what each layer adds. For the GUI map
details see [gui-map.md](gui-map.md); for what breaks see [limitations.md](limitations.md).

## The layers

```
LLM agent (Copilot Agent mode, Claude Code, Cursor …)
   │  tool calls (JSON-RPC over stdio, one at a time)
   ▼
mcp_server.Server         tool name → Session method; errors go back to the model as text
   ▼
session.Session           one attached app (a process: all its windows and dialogs)
   │   ├─ snapshot.app_root   ── UIA CacheRequest, one round trip per top-level window
   │   ├─ RefRegistry         ── e42-style refs that stay stable across snapshots
   │   ├─ selector / model    ── resolve a ref or selector to one Node, render text
   │   ├─ actions             ── UIA pattern → (policy allowing) keyboard → mouse
   │   ├─ nativemenu          ── Win32 menu bar: read the HMENU, post WM_COMMAND
   │   ├─ guimap.GuiMap       ── learned screens and transitions (JSON on disk)
   │   └─ recipe              ── replay a step list (recipes and ui_batch)
   ▼
Target application (Eclipse, a WinForms app …). Nothing is focused under input policy no-input
```

What enters the model's context is always **text**: compact snapshot lines, change reports,
error messages with candidate selectors. `ui_screenshot` is the only image, and a last resort.

The transport (`mcp_server.serve`) reads one JSON message per line (UTF-8) and answers a line it can't parse with a
JSON-RPC "parse error". A UTF-8 byte order mark before the first message is skipped: Windows PowerShell sends one on
redirected stdin under code page 65001.

## One `ui_act`, step by step (`Session.act`)

1. **Resolve** the target (ref or selector): take a full snapshot and match it. Retry every 0.25 s
   until the timeout (default 5 s) runs out. With zero or several matches, the error lists the
   closest candidates with their selectors, so the model can fix the call itself.
   With `changes=false` (`Session._locate`) a ref from the last whole read whose element has a runtime id of its own
   is read alone with its subtree (`Session._ref_alone`, `snapshot.refresh`); anything else is resolved as above.
2. **Wait until usable**: a disabled element is found again until it is enabled or the timeout runs out (`Session._wait_enabled`;
   a control with its own window is read again as soon as Windows enables that), then refused with how long it was waited
   for. `focus` and `close` don't wait. A disabled native menu item is waited for the same way
   (`Session._invoke_when_enabled`); a missing one fails at once.
3. **Perform**: `menu` goes through `nativemenu.invoke` (posted `WM_COMMAND`). A click on a menu-bar
   item, when the policy is `no-input`, lists the item's children instead of opening the menu. Every
   other action goes through `actions.*`: pattern first, then keyboard/mouse only if the policy allows.
   WinForms buttons and menu items are pressed by message instead of Invoke, which would hold up every read while a
   dialog is open (`clickmsg.press`; [limitations.md](limitations.md)). A `click` that no pattern can do is posted to the control's own window before the mouse is considered
   (`clickmsg.click`, `message:click`; limits: [limitations.md](limitations.md), "Disguised controls").
   `check` / `uncheck` on a box that already has that state sends nothing, also when it is disabled.
4. **Watch** (`Session._watch`): read the app at once, then again as soon as its window list changes (`windowlist.windows`,
   looked at every 20 ms), else every 0.25 s, until `diff` shows something, for at most 2 s (`model.REACTION_SECONDS`). A moved focus
   alone doesn't end it, except for `focus`. Nothing sent (a menu only listed) means one read.
   With `expect` the check waits instead (step 7) and the read it ended on is the report's: no second wait. A check that already
   held before the action could pass on the old screen: then the app gets 0.3 s first, or until its window list changes (`_old_pause`).
   `changes=false` pauses 0.3 s and skips this and steps 5 and 6. `watch=False` (`explore`, a batch's or recipe's step before a check) pauses 0.3 s and
   reads once; `watch="between"` (such a step before another action) watches too and marks `no_reaction`; `batch` watches for its combined report, unless its last step was a check; it waits for a change since the tree just before
   the last action, and reports the changes of the whole batch.
   The action already ran, so a read UIA fails for a moment while a
   window opens or closes (COMError, e.g. Office's Backstage) is retried for up to 3 s (`AFTER_READ_SECONDS`), then
   reported as a change line ("could not be read after the action") instead of an error.
5. **Report**: `diff(before, after)` gives `+` appeared, `-` gone, `~` changed. Rebuilt but identical
   controls are ignored, and so are keybinding suffix flips (`Save` ↔ `Save (Ctrl+S)`).
6. **Opened windows** (`_after_action`): any new top-level window comes back in `opened` with its
   interactive controls rendered (up to 80 nodes). The window is recorded in the GUI map as a screen,
   plus a transition: "this action, from that screen, opened this window". In parked mode it is
   moved off-screen.
7. **Verify** (before the report, see 4): an optional `expect` list is polled by reading the tree. Conditions that are all on refs read only
   their elements (`Session._refs_alone`); a ref that no longer answers, or a selector, reads the whole app.
8. **Record**: if a recipe recording is running, the successful step is appended with its stable selector.

The reply names the `method` used (`invoke`, `bm_click`, `value`, `native_menu:wm_command`, `input:keyboard` …).
When physical input was used, it adds a `note`.

## The two loops the model is told to use (`INSTRUCTIONS` in `mcp_server.py`)

**Fast path**: few model turns. Works once the app has been seen before.

```
ui_attach ─► ui_map ──────────► known screens and how to open each one
              │ ui_map(screen) ► controls of a screen with selectors (no snapshot needed)
              ▼
            ui_goto(screen) ──► replays the shortest known path, returns the screen's controls
              ▼
            ui_batch([...]) ──► fill the form, click OK, expect …: one call, one change report
```

**Slow path**: one step per turn, for a new app or a screen the map doesn't know yet.

```
ui_attach ─► ui_snapshot ─► ui_act ─► (read changes / opened) ─► ui_act … ─► ui_verify
```

Both paths feed the map: every window an action opens is learned, so the next run can use the
fast path. `ui_explore` fills the map up front (see [gui-map.md](gui-map.md)).

## Three kinds of memory, from shortest-lived to longest

| What | Lifetime | Holds | Used for |
|---|---|---|---|
| Refs (`e42`) | one MCP session (in memory) | element identity | short targets between snapshots |
| GUI map (`%LOCALAPPDATA%\uiagent\maps\<process>.json`) | across sessions, per app | screens, controls, transitions, menu tree | orientation and `ui_goto` without exploring |
| Recipes (`recipes/*.json`) | permanent, written on purpose | an exact, verified step list with params | deterministic replay without the model (`py -m uiagent run`) |

The progression: explore with the model (slow path) → the map remembers where things are →
a recipe captures a whole task, which then runs without any model calls.

## Where to change things

| Change | File / symbol |
|---|---|
| What the model is told, tool descriptions, schemas | `mcp_server.py`: `INSTRUCTIONS`, `TOOLS` |
| New tool | `TOOLS` + `Server.call` + a `Session` method + README tool table |
| New action or fallback | `actions.py`, dispatch in `Session.act`, `ACTIONS` set |
| Change report noise | `session.diff`, `_sig`, `_nm` |
| What a snapshot shows | `model.render`, `Node.is_interactive` / `is_interesting` |
| Ref stability | `session.RefRegistry` (runtime id first, else position among look-alike siblings) |
| Reading less than the whole app | `Session._ref_alone` (a ref), `uiagent/scope.py` + `PywinautoBackend.snapshot_scope` + `Runner.look` (a Script step's window), `Runner.keep` (an earlier step's tree); why: [adr/0006](adr/0006-ask-the-cheapest-source-that-can-tell.md); numbers in [limitations.md](limitations.md) ("Speed and turns"), harnesses `tests/integration/measure_reads.py` (reads), `measure_script.py` (a Script, per step) |
| How a Script step waits | `practice.Runner.until` (the one loop of `find`, `wait` and Script checks), `Runner.usable` (an action's control: there and enabled), `Runner._choose_menu` (a menu item), `Runner._after` and `_reacted` (the app's reaction, before the next action; `script.checks_after` says when a check decides instead), `Runner.changed` (sleep until the window list changes), `uiagent/windowlist.py` |
