# 18: Export and import Scripts

**What to build:** export a Script to one file (step list, manifest with app + version + scope + Parameters + Capabilities used, Author Parameter files, chats only if asked). It runs with that file alone. Importing for an unregistered app asks for the app path (and Project path if Project-specific). Different app version → "not verified on this version" until a run passes.

**Blocked by:** 07, 14

**Status:** ready-for-agent

- [ ] Export → import into a clean Studio → run against the fake app gives the same result
- [ ] Chats are excluded unless requested
