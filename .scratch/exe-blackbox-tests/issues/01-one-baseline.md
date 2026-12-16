# 01: One baseline

**What to build:** One branch that holds both the finished headless-parity work and the uncommitted work of the main checkout, with an exe built from it. Every later ticket starts from it.

Shared decisions: [spec](../spec.md).

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] The uncommitted work of `main` is first saved as a commit on a branch of its own, so nothing can be lost
- [x] Both are merged on a new branch; each conflict keeps the behaviour of both sides, and the ticket's comments list how each was solved
- [x] The whole unit suite passes, including the three test files only the main checkout has; results are in the comments
- [x] The exe builds from that branch and `--version` names its commit without "local changes"
- [x] The headless-parity tickets in the main checkout show their real status
- [x] Merging into `main`, pushing, and removing the old worktrees and branches wait for the user's OK

## Comments

**2026-12-16, built on `exe-blackbox-tests-01`**

Snapshot: branch `main-wip-2026-12-16` (dc821b5, parent `main` 3fae67b), made through a temporary index. Its 359 files equal the
working files; the main checkout's status, index and files were the same before and after. Afterwards only
`.scratch/headless-parity/issues/` was updated there. Tickets 01 to 09 say done, 10 says `ready-for-agent`: its last acceptance run is
incomplete.

Merge: commit bf42b49. How each conflict was solved:

| Where | Both sides | Result |
|---|---|---|
| `.scratch/headless-parity/issues/` | main: unticked copies; branch: statuses and comments | The branch's. Main's had no line the branch lacks |
| `session.RefRegistry` | Both stop a look-alike from taking the ref of an element that is still there | Main's: same rule, in one pass, and the map is cut back when it grows |
| `session.attach` | main: retries an unreadable moment; branch: names a window without title after another one of the app | Both |
| `session.expect` | main: a bad selector fails at once, unreadable at the timeout raises; branch: unreadable at the timeout is a failed check | Main's early answer for selectors, the branch's failed check at the timeout |
| `session._unreadable` | The same helper in both | One copy |
| `actions` (call still running) | main: new `_pattern_call` with the old text; branch: a clearer text | One text (`BUSY`), the branch's |
| Wait with an unknown state (no text conflict; a test of each side contradicted the other) | main: `normalize` refuses it; branch: a Script saved earlier opens and its run fails at that step | `normalize` for a Script that is saved or imported, `script.opened` for one already saved |
| Practice `Runner.wait`/`check` (no text conflict) | main: waits know all states and `value`; branch: no key of a check may be passed over | Waits and postconditions of Capabilities evaluate every key of a check; an unknown one fails at once |
| `test_session_after_read.py`, `README.md`, `AGENTS.md`, `workspace/AGENTS.md` | Each side added text | Both; the row saying headless parity is "not built yet" is gone |

Consequence: a `.zip` export of an old Script with an unknown wait state is refused on import, with the state named.

Results:
- `py -3 -m pytest tests/unit -q`: 789 passed, including `test_actions_slow_expand.py`, `test_big_trees.py`, `test_runner_steps.py`; two of the
  789 are new here (an old Script opens, a Capability's checks).
- `build-exe.ps1` with its bridge step: `uiagent bf42b49 Merge the main checkout's ... (exe, built 2026-12-16 07:19 UTC)`, no "local changes".
- With that exe on a hidden desktop: the demo app through `uiagent call`, and the Notepad++ Script twice: 2 passed. Eclipse, Excel and
  Windows Notepad were not run on it.

Nothing was merged into `main`, pushed or removed.
