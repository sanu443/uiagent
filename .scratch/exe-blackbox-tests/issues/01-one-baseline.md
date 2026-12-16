# 01: One baseline

**What to build:** One branch that holds both the finished headless-parity work and the uncommitted work of the main checkout, with an exe built from it. Every later ticket starts from it.

Shared decisions: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] The uncommitted work of `main` is first saved as a commit on a branch of its own, so nothing can be lost
- [ ] Both are merged on a new branch; each conflict keeps the behaviour of both sides, and the ticket's comments list how each was solved
- [ ] The whole unit suite passes, including the three test files only the main checkout has; results are in the comments
- [ ] The exe builds from that branch and `--version` names its commit without "local changes"
- [ ] The headless-parity tickets in the main checkout show their real status
- [ ] Merging into `main`, pushing, and removing the old worktrees and branches wait for the user's OK
