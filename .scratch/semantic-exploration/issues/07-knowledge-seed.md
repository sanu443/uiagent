# 07: Knowledge seed from docs

**What to build:** I can point Exploration at docs I already have (or the app's own help). The agent reads them and
writes the app index: what the app is for, its areas as a routing table ("open this when the task is …"), the app's
own terms, and candidate Goals. Everything from docs is marked `unverified`. If an App Model already exists, the
seed adds to it instead of replacing it.

Stories: 1, 2, 3, 4, 27.

**Blocked by:** 02

**Status:** ready-for-agent

- [ ] Seed step takes a docs location and the injected agent; stub agent returns canned areas, terms and goals
- [ ] App index gains areas (one line each with the task that opens them), a glossary of app terms and candidate Goals, all marked `unverified`
- [ ] Area guides are created as empty stubs for each seeded area
- [ ] Re-seeding an existing App Model keeps observed (`seen`/`described`/`verified`) items untouched
- [ ] App index stays routing-only (same test as 02)
- [ ] App Model guide documents the seed step and the `unverified` marker
