# 02: `ui_act` waits for a disabled control or menu item

**What to build:** An agent that acts on a control about to be enabled gets the action done, instead of an immediate "is disabled". The wait stays within the call's timeout.

Shared decisions: [spec](../spec.md), "For every wait" and P1. Same function as ticket 03 and `disguised-controls` 01: don't build them at the same time.

**Blocked by:** 01 (the demo app that reacts late, and the error wording)

**Status:** ready-for-agent

- [ ] `ui_act` waits within its timeout for a disabled target to become enabled, also with `changes: false`
- [ ] It waits the same way for a disabled menu item. A missing menu item still fails at once with the list of items there are
- [ ] `focus` and `close` still work on disabled controls
- [ ] On timeout the error says the control was found but still disabled, and for how long
- [ ] The action is sent once; a hung app is still refused as today
- [ ] Tests at the `Session.act` seam that fail on the baseline first, plus the probe's "button enabled late" case on the demo app, on a hidden desktop
- [ ] Documentation updated: tool description, README tool table, manual, workflow guide, limitations
