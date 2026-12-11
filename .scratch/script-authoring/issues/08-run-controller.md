# 08: Running from Studio

**What to build:** Run starts the app from its path if not running, attaches if running. Pressing Run shows a plain-language preview with values filled in and asks confirmation for steps the App Model marks dangerous. Runs are recorded on the PC (when, values, per-step result, failure point) with "Run again with these values".

**Blocked by:** 06

**Status:** done

- [x] Preview comes from the step list, no LLM call
- [x] Dangerous step → confirmation required; declining runs nothing
- [x] Run history lists past runs only when opened; Run again reuses their values
- [x] UI adds nothing on screen unless the user asks for it (details behind an explicit click)
