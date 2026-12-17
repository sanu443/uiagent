# 01: An agent can click a disguised control

**What to build:** `ui_act` clicks a control that the app describes as plain text, such as a WinForms Label with a click handler. The mouse, the keyboard focus and the foreground window stay as they are. The result names the method `message:click`.

Shared decisions: [spec](../spec.md), "The message click", "Before sending" and "Words the model reads". Same function as `wait-for-the-app` 02 and 03: don't build them at the same time.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] `click` tries the message click after every accessibility action failed or none exists, and before the physical mouse, under every policy. An action that reported busy is not followed by one
- [ ] It is sent only to an element with its own window whose rectangle matches, at the centre of the client area, in that window's DPI context. Never to an ancestor
- [ ] A minimized window is shown, and a covered one is brought to the front, both without activation
- [ ] Refused with a clear reason, with nothing sent: no window of its own, still covered, or a dialog blocking the window (named)
- [ ] It counts as `no-input`, also on a PC limited to it, and passes the same safety gate as any click: "Flash" or "Erase" on a text still asks
- [ ] Only `ui_act` uses it for now. Script steps (ticket 03) and Surveys behave as before
- [ ] The demo fixture gains a Label with a click handler, a plain caption and an app-drawn menu bar, and keeps its native menu for the tests that use it
- [ ] Desktop tests: visible, covered, minimized, parked, behind a modal dialog, and on a hidden desktop (unproven so far). They check that the app reacted and that mouse and foreground didn't change
- [ ] A desktop test opens an item of the app-drawn menu bar, the way into vFlash until this ships
- [ ] Unit tests on the fake Windows layer: order of attempts, every refusal, policy and cap
- [ ] The instructions, the click tool's description and the manual say that a text reading like a command may be clickable
- [ ] Glossary entry "Disguised control", assumption A18, limitations, file map and test map, as the spec words them
