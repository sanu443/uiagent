# 01: Glossary and ADR for the semantic App Model

**What to build:** before any code, uiagent gets a `GLOSSARY.md` and its first ADR so every later ticket uses the
same words and respects the same decisions. The glossary defines the spec's terms: App Model, State, Transition,
Episode, Frontier, Goal, Triage, Screen card, Required-field probe, Capability, Sandbox, Knowledge status, Flow,
Parameter file. The ADR records the App Model decisions from the spec: the progressive-disclosure layout
(app index → area guide → screen card / capability → structural graph), one fact in one place, the graph written
only by the crawler, exactly two LLM call types (Triage, Describe) plus Propose/Fix Capability behind an injected
agent interface, an injected UIA backend (because of A9), Survey vs Practice safety modes, and that the existing
GUI map stays untouched for now.

Source spec: `.scratch/semantic-exploration/spec.md`.

**Blocked by:** None (can start immediately)

**Status:** done

- [x] `GLOSSARY.md` at the uiagent root defines every term listed above in one or two sentences each, using the spec's meaning
- [x] ADR `docs/adr/0001-…` records the decisions above with context and consequences, including the open Sandbox question for EXAM/vFlash
- [x] uiagent `AGENTS.md` routes to the glossary and ADR folder ("read when working on Exploration / the App Model")
- [x] `ASSUMPTIONS.md` gains entries for the bets the spec makes (one Describe call per Episode is enough; Triage prunes before clicking; a resettable Sandbox exists for Eclipse)
