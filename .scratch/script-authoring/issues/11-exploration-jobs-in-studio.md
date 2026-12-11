# 11: Exploration from Studio

**What to build:** wire Studio's Explore stub to explore() as a background job. General: estimate + explicit OK. Focused: from a chat, the agent turns the description into a Goal + skip list and waits for OK. Progress is one line, report on click. The App Model counts move behind "Details".

**Blocked by:** 01, 02

**Status:** done

- [x] Through the HTTP API with the fake app and stub agent: start, progress events, finish, App Model updated
- [x] Nothing is clicked before the user's OK
- [x] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
