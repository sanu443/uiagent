# 12: Real LLM agent adapter

**What to build:** a real implementation of the injected agent interface (Seed, Triage, Describe, Propose/Fix
Capability) so Exploration can run with an actual model, not just the stub. It reports token usage for the run
report. It must not add Python packages (corporate PCs block installs).

Open decision for the implementer to state and record in the ADR: transport (stdlib HTTP to a model API vs. calling
a local CLI such as `claude`/Copilot). Recommendation: stdlib HTTP, configured by environment variables, with the
CLI as a fallback.

**Blocked by:** 07, 09, 10

**Status:** ready-for-agent

- [ ] Adapter implements every agent call type the stub implements; selected by configuration; absent config → no-agent Survey (story 39 still holds)
- [ ] Structured output parsed and validated; a malformed answer is reported, not written into the App Model
- [ ] Token usage per call reported into the run report
- [ ] Unit test with a fake transport (no network); a manual smoke run documented
- [ ] ADR and App Model guide updated with the transport decision and configuration
