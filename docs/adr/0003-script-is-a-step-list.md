# 0003: A Script is stored as a structured step list; Python is generated from it

Status: accepted, 2026-12-11. Narrows decision 5 of [0002](0002-studio-local-pwa-over-cli-providers.md).
Spec: [.scratch/script-authoring/spec.md](../../.scratch/script-authoring/spec.md).

Authors and Operators don't read Python, yet they need a plain-language step view, a run preview with
their values filled in, a typed Parameter form tied to app controls, and import/export. If Python were the
source, all of these would have to be read back out of arbitrary code, which breaks as soon as the code
gets clever, or be written by an LLM and drift from the code. So the step list (actions, selectors,
waits, checks, Parameters with types, options, targets and form layout) is the source of truth, and the
`.py` file is generated from it to run or export. The current hand-written Flow format
(`# uiagent-flow:` header + `with step(...)`) becomes the generator's output, not an authoring format.
