# 03: A Script is a step list, run with step progress

**What to build:** a Script stored as a step list (ADR 0003) using the Capability step schema, run with values through the Practice Runner on a Backend. The Script page shows plain-language steps; a run shows one progress line, per-step detail on click; code only behind "Show code". Generated Python runs through the same runtime.

**Blocked by:** 01

**Status:** ready-for-agent

- [ ] Through the Studio HTTP API with the fake app: save a Script, run it with values, receive ok/fail step events (fail carries expected vs found), fake app ends in the expected state
- [ ] Generated Python run from a terminal gives the same step results
- [ ] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
