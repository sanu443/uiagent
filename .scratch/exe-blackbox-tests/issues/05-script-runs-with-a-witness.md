# 05: Script runs, judged by a witness

**What to build:** Tests in which one uiagent process runs a Script and a second one watches the app's tree.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04 (The suite, with the reading commands)

**Status:** ready-for-agent

- [x] Notepad++: a Script opens a new tab and types a text; the witness saw the tab, then the text
- [x] Eclipse: a Script starts on the given workspace and creates a project; the witness saw the right workspace, the wizard and the project, in that order, and the project is on disk
- [x] Each passes twice from a fresh start with different Parameter values
- [x] A Script with one wrong selector, and one with a false expected value, fail at that step with exit 1 and a report that names it
- [x] A Script that passes but does something else than the test expects is caught by the witness
- [x] An app already open on another desktop gives exit 2 and the flags that answer
- [x] An exported Script runs from its zip
- [x] The user's Notepad++ settings and Eclipse workspaces are unchanged

## Comments

**2026-12-16, built (branch `exe-blackbox-tests-05`).** Group `scripts`: `tests/blackbox/test_scripts.py`; witness checks
`tests/blackbox/checks.py`; its Scripts `tests/blackbox/scripts/<app>/<name>/script.json`; guide `docs/blackbox-tests.md`
("Witness checks").

- Each run: `test APP/SCRIPT --workspace <Box> --start --new-instance --background --log <Box>` in a new Box (a fresh start), the
  Witness (`tree --watch --background --process X --wait N`) started before the app. Notepad++ with its own `-settingsDir`
  (`box.notepad_pp_app`); Eclipse with a new workspace and its own `-configuration` folder (`box.eclipse_app`, new): Eclipse's
  own `configuration` stays untouched too.
- Decision: "the witness saw the tab, then the text" = a tree with tabs `new 1, new 2`, window `new 2 - Notepad++` and no editor
  holding the full text yet, then a *later* tree where a Scintilla pane's name is the text and the window is `*new 2 - Notepad++`
  (so text typed into another tab doesn't count). The first state lasts while the text is typed, so it isn't missed.
- Decision: Eclipse's "right workspace" = the workbench window's `title` (Win32 title, not the UIA name, which is `Eclipse SDK`)
  starts with the workspace folder's name, which is unique per run (`ews-xxxxxx`).
- Decision: "from a fresh start with different Parameter values" = parametrized tests, each in its own Box (two texts, two
  project names).
- The must-fail test: `test_a_script_that_passes_but_does_something_else_is_caught` (a Script typing into the first tab passes
  its own checks; `npp_new_tab_with_text` raises).
- Broken Scripts: exactly one `::step fail` ending with the step's `say`, then `::expected` / `::found`, no step after it,
  `::done FAILED`, and both the printed failure report and `report <log>` name the step.
- Already open: Notepad++ open on the Box's hidden desktop, `test ... --start --background` run with another `UIAGENT_DESKTOP`:
  exit 2, `::question` naming `--use-open` and `--new-instance`, nothing started on that desktop.
- Product change: `run-script ZIP --background` (it had no way to reach an app on the hidden desktop): the command runs again
  on the hidden desktop and attaches to the app there; it still starts nothing. Unit test in `tests/unit/test_background.py`;
  AGENT_MANUAL.md (COMMAND REFERENCE, `run`/`run-script` section), docs/background.md, docs/studio.md. The zip test: `app add`,
  `script save`, `script publish`, `operator export`, `engine stop --force`, then `run-script --background` on a Notepad++
  started in the Box, judged by the Witness.
- User's files: fixture `untouched` compares `checks.user_files()` (the user's Notepad++ `config.xml`/`session.xml` hashes,
  every file outside `.metadata` in `~/eclipse-w*`, and the projects registered in `.metadata`) before and after the
  Notepad++ and Eclipse runs. Eclipse's `.metadata` itself is left out: an Eclipse the user has open writes there.
- Shared fixtures, backwards compatible: `Witness.until(..., after=i)`, `Box.eclipse_app`, `Box.add_script`.
- For ticket 10: judge an LLM-made Script with `checks.npp_new_tab_with_text(w, text)` / `checks.eclipse_new_project(w, ws,
  name)` + `eclipse_project_on_disk`, generic order with `checks.in_order`.
- Run at c84f19d (after merging the tip of `exe-blackbox-tests`): `py -3 -m pytest tests/blackbox -q --group scripts` = 9 passed in
  8 min 45 s (each Eclipse test ~3 min); `tests/unit` = 962 passed. The first Eclipse attempt failed on the UIA name `Eclipse SDK`
  (fixed: the check reads the window `title`).
