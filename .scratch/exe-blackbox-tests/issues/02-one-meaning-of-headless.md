# 02: One meaning of "headless"

**What to build:** "Headless" means using uiagent without Studio's page, everywhere. The lowest input policy is called `no-input`, and the docs route from a short page to focused guides.

Shared decisions: [spec](../spec.md).

**Blocked by:** 01 (One baseline)

**Status:** ready-for-agent

- [ ] `no-input` works in every place that takes a policy: tools, commands, `UIAGENT_MAX_POLICY`, saved Scripts and recipes
- [ ] The old value `headless` still works in all of them, and the current policy is always shown as `no-input`
- [ ] Docs, tool descriptions, the model's instructions and the manual use Headless, Background run and Input policy as the glossary defines them; historical run reports stay as they are
- [ ] A short headless guide says what it is and routes to commands, sessions, Background runs, conversations, MCP and run logs; the run log has a guide of its own
- [ ] The manual starts with a table from task to section
- [ ] An ADR records why the command line is the public interface and the HTTP API is internal
- [ ] From the root instructions each of these topics is reached in at most three reads, and no link is broken
