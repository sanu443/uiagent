# 09: The rest of Studio

**What to build:** Tests for the remaining command groups, and a check that each command in the manual has a black-box test.

Shared decisions: [spec](../spec.md).

**Blocked by:** 05 (Script runs, judged by a witness), 06 (MCP and sessions), 07 (Exploration and the App Model), 08 (Conversations by id)

**Status:** wontfix — replaced by the http-api spec ([../../http-api/spec.md](../../http-api/spec.md), "What happens to the earlier spec")

- [ ] Conversations (ticket 08): listing, creating, renaming, deleting and the errors without an LLM
- [ ] Apps, Projects and settings: add, show, change and forget, with the result read back by another command
- [ ] Scripts: save, compare, roll back, test-run and publish; an unproven repair can't be published
- [ ] Parameters: types, validation errors, and Parameter files of Author and Operator
- [ ] Operator: runs the published revision and not a newer draft; run history; export and import into a clean data folder
- [ ] Python Scripts: save, run, and a failing one
- [ ] Engine: starts by itself, is reused, and stops only after asking while busy
- [ ] Provider state is read without signing anyone in or out
- [ ] A test lists each manual command without a black-box test and fails; permanent exceptions are few and each has a reason
