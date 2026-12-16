# The whole tree and the Witness: `uiagent tree`

`uiagent tree` prints an app's accessibility tree as UI Automation reports it, as one JSON line; `--watch` prints a new line
for each change. It is the **Witness** ([GLOSSARY.md](../GLOSSARY.md)) that black-box tests and the work PC's release tests
use to judge what an app showed while another uiagent process drove it. `snapshot` is the short outline for an LLM; this is
for a program. The JSON fields, options, exit codes and examples are the contract in [AGENT_MANUAL.md](../AGENT_MANUAL.md)
(section `tree`); change them there and in the code together, since tests in other processes depend on them.

## Entry points

| What | Where |
|---|---|
| Options, the single read, `--watch` and how it ends, the JSON of one element | `uiagent/tree.py`: `options`, `main`, `line`, `element`, `watch`, `reader_gone` |
| The capture: every window of one pid, no depth limit, no labels, no rewritten states, every pattern UIA knows, children that could not be read | `uiagent/snapshot.py`: `windows_as_reported`, `_build_whole`, `_list_once`, `caption`; `uiagent/_uia.py`: `ALL_PATTERNS`, `cache_request(all_patterns=True)` |
| `--background`: the copy on the hidden desktop ends with its caller; a one-file build's process ends with its unpacker (the released folder build has none) | `uiagent/background.py`: `run(tied=True)`, `end_with_unpacker` ([background.md](background.md)) |
| Passwords never printed by other reading commands either | `Node.shown_value` (`uiagent/model.py`), `Session.describe` / `read` / failed checks (`uiagent/session.py`), `script._state_of` |

## How it works

- **Capture.** One `FindAllBuildCache` over the desktop's children with the app's pid, a subtree CacheRequest in the
  control view. Unlike `snapshot.app_root` it does not mark a minimized window's descendants on-screen, guess labels, cut
  the title, or stop at a depth. When `GetCachedChildren` fails it reads the element once more live; if that fails too, the
  element gets `children_error` instead of looking like a leaf.
- **Once each.** UIA lists an owned dialog under its owner and often again at the top level. `_list_once` keeps the deepest
  listing of an element with the same hwnd, runtime id and control type (only real windows: some toolbars share runtime ids).
- **Passwords.** `element` leaves out a password field's value, its descendants' values, and a name holding the value;
  `left_out` lists what was left out.
- **Output.** ASCII JSON (`json.dumps` default), one line, flushed: no console code page can damage it, and it is valid UTF-8.
- **`--watch`.** Reads every `--interval`; prints a line only when `windows` differs from the last printed one (focus and
  rectangles count). A read that raises COMError or finds no window counts in `unreadable` and is waited out; the app counts as
  closed when its pid no longer runs with the same start time (`background.running_since`). Ends with an `end` line on
  `closed`, `time` (`--seconds`) or `stopped` (Ctrl+C); silently (exit 0) when its stdout reader is gone (`reader_gone`, polled
  each read since a still app writes nothing) or the pipe breaks.
- **Ending the process.** With `--background` the command restarts itself on the hidden desktop through `background.run(tied=True)`:
  a job object with kill-on-close, so killing the process you started ends the copy too. From a one-file build (not
  the released folder build), `end_with_unpacker` ends uiagent when the unpacker (the pid the caller holds) is killed.

## Limits

- One read of a big app takes long (Notepad++ and Eclipse: [limitations.md](limitations.md)); a state shorter than a read plus
  `--interval` can be missed.
- Control view only: elements an app marks as pure layout (raw view) are not listed.
- Text offered only through the Text pattern is not in `value`.

## Tests

- `tests/unit/test_tree.py` on `tests/unit/fakeuia.py` (a fake UIA at the COM boundary): every element once and whole,
  passwords, `children_error`, `--watch` lines and endings. `tests/unit/test_passwords.py`: `find`, `describe`, `read` and
  failed checks never print a password.
- `tests/integration/test_tree.py` (`UIAGENT_BACKGROUND=1`, `UIAGENT_EXE` for the exe): against pywinauto on a minimized demo
  window, beside another process's Script on the demo app and Notepad++, in both PowerShells, and every way it ends.
