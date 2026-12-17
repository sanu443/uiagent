# 04: A restart waits until the old app has closed

**What to build:** When Studio restarts an app on another Project on the user's desktop, it starts the app only after the old one has ended. If the app is still open after 20 s, perhaps because it asks about unsaved work, nothing is started and the user is told.

Shared decisions: [spec](../spec.md), P4. The restart on the hidden desktop already waits; its behavior doesn't change.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The restart waits until the app's processes have ended, up to 20 s, and starts the app as soon as they have
- [ ] If they haven't ended, nothing is started, and the answer says the app is still open and may be asking something
- [ ] The app is never ended by force
- [ ] Tested where Studio's Project tests already replace the process calls: closes at once, closes late, never closes. The last two fail on the baseline first
- [ ] Documentation updated: Studio guide, limitations, and the manual if the answer is visible through the API
