# 06: Describe — Episodes become Screen cards and area guides

**What to build:** with an agent injected, the Survey groups its steps into Episodes (one dialog chain from open to
dismiss, capped by an action budget) and makes **one Describe call per Episode**. The call gets each State's
controls once plus each step as "action + change", never full trees. The answer becomes Screen cards (purpose,
fields and meaning, constraints, dangerous buttons, how to reach it by Transition name, status) and area guides
(their Screens, Capabilities, Frontier). Described States move from `seen` to `described`. Without an agent, the
run behaves as in 02.

Stories: 14, 15, 16, 26 (area + card layers), 28, 29, 30.

**Blocked by:** 02

**Status:** done

- [x] Agent is an injected interface; tests use a stub agent returning canned Describe answers
- [x] One Describe call per Episode: a fake app with three dialog chains produces exactly three calls (asserted on the stub)
- [x] Episode action cap splits an over-long chain into several Episodes
- [x] Describe input contains each State's controls once and steps as action + change (asserted on the stub's received input shape, not prompt text)
- [x] Screen cards and area guides written in the App Model tree; cards link to Transitions and Capabilities by name, never copy steps
- [x] Knowledge status `seen → described` on described States; agent prose never written into the structural graph
- [x] Run report adds States described and tokens used (as reported by the agent)
- [x] App Model guide documents the Screen card and area guide formats
