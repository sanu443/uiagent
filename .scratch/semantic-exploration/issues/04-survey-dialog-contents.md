# 04: Survey inside dialogs — tabs, tree pages, inputs, Next

**What to build:** the Survey looks inside each opened dialog, not just at its first page. It explores in the order
menus → read-only dialog content (tabs, preference tree pages) → inputs → Next, recording each page as a State and
each move as a Transition, then dismisses with Cancel. This is what lets the Survey reach New Java Project's second
page or a Preferences sub-page. Items it hasn't reached yet stay in the Frontier with status `unknown`.

Stories: 13 (and the "follow Next" fix from pass 1).

**Blocked by:** 03

**Status:** ready-for-agent

- [ ] Fake wizard with two pages: the Survey records both pages as States, a Next Transition between them, and dismisses with Cancel
- [ ] Fake preferences dialog with a tree of pages: each page becomes a State reached by a select Transition
- [ ] Fake tabbed dialog: each tab page becomes a State
- [ ] Exploration order observable in the result: all menu States are recorded before any input or Next action is taken (asserted on the App Model / action log, not on internal crawler order)
- [ ] When the budget runs out, unreached items remain in the Frontier with status `unknown`
- [ ] App Model guide updated with the exploration order and Frontier semantics
