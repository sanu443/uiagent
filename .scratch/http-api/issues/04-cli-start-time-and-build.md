# 04: CLI start time and the build shape

**What to build:** Measure, choose and build the CLI's release shape so a command starts fast; keep the release a frozen build that needs nothing installed.

Shared decisions: [spec](../spec.md).

**Blocked by:** none

**Status:** done (merged into http-api)

- [x] Measured on this PC, cold and warm, 10 starts each of `--version` and one engine-backed command: one-file exe (today), `--onedir`, `py -m uiagent` from source. Numbers in `docs/release.md`
- [x] The choice and its reason recorded (ticket comment + `docs/release.md`); if `--onedir` wins, `build-exe.ps1` builds it for both programs (`uiagent.exe`, `uiagent-studio.exe`), `frozen.py` still finds itself, and `START_TIMEOUT` in `studio/engine.py` is revisited
- [x] `publish-release.ps1` stages the chosen shape (a onedir build ships as one zip with checksums); `-StageOnly` works; nothing is published
- [x] `release-tests/run-tests.ps1`, `build-release-tests.ps1` and `tests/blackbox/` (`box.py`'s copy of the exe and its stale-exe check) work with the chosen shape; their unit tests pass
- [x] Running from source is documented as an alternative for a PC with Python
- [x] File map, `docs/release.md`, `docs/release-tests.md`, the manual's download section updated

## Comments

**Measured** (2026-12-16, home PC, commit 4fbe84d; 10 starts each, median s (min-max)). Cold = each start from a fresh copy in a
new folder plus a new data folder (so `app list` also starts the engine); warm = the same copy after one start, engine running.
Engine-backed command: `app list --json`.

| Shape | `--version` cold | warm | `app list` cold | warm |
|---|---|---|---|---|
| one-file exe | 10.31 (9.92-10.83) | 1.83 (1.64-2.02) | 15.06 (14.47-16.16) | 1.98 (1.87-2.32) |
| `--onedir` | 0.66 (0.62-0.77) | 0.31 (0.30-0.36) | 4.49 (4.11-5.57) | 0.66 (0.53-0.76) |
| `py -m uiagent` | 0.29 (0.24-0.33) | 0.24 (0.22-0.27) | 4.35 (4.05-5.86) | 0.42 (0.39-0.48) |

**Decision: `--onedir`.** 6x faster warm, 15x cold, close to source, and still a frozen build that needs nothing installed.
One spec (`build-exe.spec`), two EXEs (console `uiagent.exe`, windowed `uiagent-studio.exe`) and one COLLECT sharing
`_internal\`: `dist\uiagent\`, ~40 MB (each exe ~7.5 MB with its own PYZ). The two-exe split stays.

- Release: `uiagent.zip` (the folder's files at the zip's top, so `tar -xf uiagent.zip -C <bin>` puts `uiagent.exe` in `<bin>`),
  ~23 MB, + manual + SHA256SUMS; step 6 downloads the zip back. The separate `uiagent.exe` / `uiagent-studio.exe` assets are gone.
- `frozen.ONEFILE` (`unpacks_to_temp`): only a one-file build ties itself to its unpacker and sets
  `PYINSTALLER_RESET_ENVIRONMENT` for detached children; the folder build does neither (a folder build tied to its parent would
  end with whatever started it).
- `START_TIMEOUT` (engine, sessions) revisited and kept at 60 s: it only bounds a start that never answers (an exiting engine is
  seen at once by `proc.poll()`), and a fresh install on a work PC with slow antivirus can be far slower than the 4.5 s here.
- Release tests and the Box copy `uiagent.exe` and, when present, `_internal\` beside it (`Copy-Item -Recurse` /
  `shutil.copytree`, ~0.3 s); processes stay identified as before (ExecutablePath / pid + creation time). `acceptance-test.ps1`
  copies `_internal\` too.
- **For ticket 05 (`exe_problem` contract, unchanged in shape):** `exe_problem(exe, head) -> None | str`. `exe` is the build's
  `uiagent.exe` (default `--exe` is now `dist\uiagent\uiagent.exe`); problem when the file is missing, `--version` is not an exe's
  line (`uiagent <hash> ... (exe ...)`), or the hash is not a prefix of `head`. It does not check `_internal\` (a lone exe fails its
  `--version`). The Box copies `exe` + `exe.parent/_internal` into its folder; `box.exe` is `box.dir/uiagent.exe`. The Studio exe is
  in the same folder (`dist\uiagent\uiagent-studio.exe`) but the Box does not copy it.
- Pre-existing flake seen: `test_studio_author.py::test_an_approval_round_trip` fails ~1 in 10 runs, also on the untouched
  `http-api` tip (measured 1/10 there). Not touched.
- Checked on the build of b9cf987: `--version` of both exes; `run-py` in the build sees `FROZEN=True, ONEFILE=False`,
  `_MEIPASS = dist\uiagent\_internal`; `publish-release.ps1 -StageOnly -SkipTests` staged `uiagent.zip` (23.4 MB), whose
  `tar -xf` copy runs; black-box groups `suite` (7 passed) and `reading` passed; `run-tests.ps1` on the real build with no app:
  version test passed (the run fails for want of an app, as it should). Copying `_internal\` into a Box takes ~0.25 s.
  Not run: the release tests on real apps (Notepad++, Notepad, Eclipse) with the folder build; their copy step is covered by
  `test_a_folder_build_is_tested_with_its_internal_folder`.
