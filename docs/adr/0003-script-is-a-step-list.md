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

## Refinements (ticket 03, 2026-12-11)

- The step list is stored as `<App Model>/scripts/<id>/script.json`, one folder per Script so revisions,
  named Parameter files, chats and run history can sit beside it (Script store: `uiagent/studio/scripts.py`).
- One runtime, `uiagent.script.run`, executes a step list on a Backend through the Practice `Runner` and
  emits the step events. The generated `.py` embeds the step list and calls that runtime (`script.main`);
  it is not a translation of the steps into `Session` calls, so a terminal run and a Studio run cannot drift.
- Plain-language step text is generated from the step (`script.say`) unless the step carries its own `say`.
- Hand-written Python Scripts saved before this are not converted (they can't be read back into steps):
  Studio keeps listing and running them as before. New Scripts are step lists; the bundled sample was converted.

## Refinements (tickets 06–08, 2026-12-11)

- Parameters are typed in the step list itself (`kind`, `target`, `screen`, `group`, `options`, `required`);
  missing targets and kinds are read off the steps that use them. Two step forms carry the non-text kinds:
  a `check` with `"value": "${flag}"` (tick or untick) and `"each": "<checklist>"` (once per ticked item).
  `script.concrete` expands them, so the preview, the danger check and the run see the same steps.
- Validation (`script.problems`) and the preview are pure functions of the step list and the values; Studio
  adds only what the App Model knows (measured options, required, dangerous controls), read-only.
