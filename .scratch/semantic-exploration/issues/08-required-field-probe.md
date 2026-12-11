# 08: Required-field probe

**What to build:** for each form, a deterministic probe measures which fields are required instead of letting the
LLM guess. It varies the fields one at a time and watches what enables Next/Finish or which error appears, and
records per field: required (measured), accepted values tried, error text shown. The results land in the Screen
card's field list. No OK/Finish is ever pressed.

Stories: 17, 18.

**Blocked by:** 04, 06

**Status:** ready-for-agent

- [ ] Fake form where field Z enables Next: the Screen card marks Z required and the others not
- [ ] Fake form that shows an error message for an invalid value: the card records that value as rejected with the error text
- [ ] Probe never invokes OK/Finish/Apply and restores or Cancels the form afterwards
- [ ] Required flags on the card are marked as measured, distinct from agent-written prose
- [ ] Works with no agent configured (fields recorded on the structural side if no card exists yet)
- [ ] App Model guide documents the probe and what it writes
