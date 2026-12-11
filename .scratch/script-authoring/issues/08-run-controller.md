# 08: Running from Studio

**What to build:** Run starts the app from its path if not running, attaches if running. Pressing Run shows a plain-language preview with values filled in and asks confirmation for steps the App Model marks dangerous. Runs are recorded on the PC (when, values, per-step result, failure point) with "Run again with these values".

**Blocked by:** 06

**Status:** ready-for-agent

- [ ] Preview comes from the step list, no LLM call
- [ ] Dangerous step → confirmation required; declining runs nothing
- [ ] Run history lists past runs only when opened; Run again reuses their values
- [ ] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
