# 02: Try it on vFlash

**What to build:** Proof on the real app. A release with ticket 01 goes to the work PC, whose agent clicks "Open ..." on vFlash's start page and tries File > Open in the menu bar. It comes early because nobody has confirmed that vFlash reacts to this click.

Shared decisions: [spec](../spec.md), last paragraph of "Testing Decisions" and "Further Notes". Needs the user: the OK to publish, and the work PC.

**Blocked by:** 01

**Status:** ready-for-human

- [ ] Commit 72b7a98 (the release tests published with the exe) is merged into `http-api`
- [ ] The release gate passes on the staged build
- [ ] The user gave the OK, and `test-latest` is published
- [ ] On the work PC: the result of clicking "Open ..." (method, what changed) is written below
- [ ] On the work PC: the result of File > Open through the menu bar is written below
- [ ] If the click was ignored: the control's class name and framework are written below, and the spec is looked at again before more is built on it
- [ ] Assumption A18 and the limitations say what was found
