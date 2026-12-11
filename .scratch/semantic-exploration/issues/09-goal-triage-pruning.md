# 09: Goal-directed exploration with Triage

**What to build:** I give Exploration a Goal in plain words ("project management: create/remove projects, add
classes and interfaces"). At each new Frontier the agent makes one Triage call: input is the Goal plus the Frontier
items as one-line labels; output is a ranked list and skips with reasons. The crawler explores in that order and
never clicks skipped items. Pruned items are recorded with status `pruned`, the reason and the Goal, so a later Goal
can revisit them.

Stories: 19, 20, 21.

**Blocked by:** 04

**Status:** done

- [x] Goal parameter on the Exploration entry point; without a Goal the Survey behaves as before
- [x] One Triage call per new Frontier (asserted on the stub)
- [x] Fake app with an irrelevant branch (e.g. a Languages preferences page): stub skips it, the fake backend shows it was never clicked
- [x] Pruned items appear in the area guide's Frontier with `pruned`, reason and Goal
- [x] A later run with a different Goal can rank a previously pruned item and explore it
- [x] Run report adds items pruned
- [x] App Model guide documents Goals, Triage and pruning
