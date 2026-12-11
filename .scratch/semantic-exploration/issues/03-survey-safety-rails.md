# 03: Survey safety rails — deny list, system dialogs, stuck dialogs, settle

**What to build:** the Survey can be pointed at a real app without being able to change anything. The crawler
never fires deny-listed items (delete, remove, exit, restart, install, update, run, commit …), never presses
OK/Finish/Apply in Survey mode, skips OS file dialogs and other system dialogs, stops and reports when a dialog
won't dismiss, and waits until the tree stops changing before recording a State so transient screens like
"Loading..." never become States. Pass-1 prototype fixes carry over (act by supported pattern, settle until
stable, allow list, extra menu entries).

Stories: 6, 7, 8, 9, 11.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] Fake app with deny-listed menu items: the run report lists them as skipped and the fake backend shows they were never fired
- [ ] Fake app where a menu item opens a system file dialog: it is closed/skipped and nothing inside it is touched or recorded
- [ ] Fake dialog that ignores Cancel/Close: the run stops, reports the stuck dialog, and fires nothing after it
- [ ] Fake dialog that shows "Loading..." for a few snapshots then its real content: only the settled State is recorded
- [ ] Survey mode never invokes OK/Finish/Apply (asserted on the fake backend's action log)
- [ ] Deny list and system-dialog skip list are documented in the App Model guide; `docs/limitations.md` updated if a limit changes
