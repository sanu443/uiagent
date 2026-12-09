# Assumption ledger

What this project is betting on. Updated whenever evidence changes.

## A1: We build on an existing, popular open-source base rather than from scratch
- Status: holding (decided 2026-12-09 by Mihai: "base your work on existing projects")
- Choice: pywinauto (6.5k stars, BSD-3, Python, `pip --user`, no admin). uiagent adds only the agent layer.
- Evidence (GitHub API and code reading, 2026-12-09):
  - vercel-labs/agent-desktop, 28.6k stars, Apache-2.0: headless UIA CLI with MCP. It refuses to open Eclipse's menu bar headless (POLICY_DENIED), its refs last one snapshot, and its output is ~21 KB of JSON for Eclipse. It's written in Rust.
  - CursorTouch/Windows-MCP, 12.7k stars, MIT: Click/Type resolve labels to screen coordinates and move the real mouse. PostHog telemetry is on by default. It needs Python 3.14+ and pulls in dxcam/pillow/fastmcp.
  - microsoft/UFO, 10.3k stars: full agent that needs its own LLM endpoint.
  - pywinauto already implements headless Win32 menus (WM_INITMENUPOPUP + WM_COMMAND), UIA pattern actions, ComboBox selection and keyboard input.
- Implication if broken: the agent layer (snapshot, refs, selectors, recipes, MCP) is ~1.5k lines and only touches pywinauto through wrappers, so it could be moved onto another base.
- Last checked: 2026-12-09

## A2: UIA patterns can drive every control headlessly
- Status: broken, mitigated
- Evidence: Eclipse's native menu bar ignores ExpandCollapse.Expand and blocks on Invoke without showing a menu. agent-desktop refuses the same action. Reading the HMENU (pywinauto Menu) and *posting* WM_COMMAND opened File > New > Java Project and Help > About without Eclipse taking the foreground.
- Implication: classic menus go through the native channel (`menu` action). Owner-drawn or ribbon menus still need UIA elements or keyboard policy.
- Last checked: 2026-12-09

## A3: UIA runtime ids identify an element across snapshots
- Status: shaky, mitigated
- Evidence: MSAA-proxied toolbar buttons share one runtime id, and SWT split buttons get a new id on every query. With the RefRegistry fallback (parent ref, role, name, id, nth), 128/128 uniquely-pathed Eclipse elements kept their ref across snapshots (test_refs_survive_snapshots).
- Last checked: 2026-12-09

## A4: A whole Eclipse window can be snapshotted fast enough for an agent loop
- Status: holding
- Evidence: one CacheRequest, ~170-300 nodes with 36 properties each in 0.4-0.7 s. For comparison, pywinauto's descendants() took 1.5 s for the same window reading only 4 properties.
- Last checked: 2026-12-09

## A5: The agent never needs coordinates or screenshots
- Status: holding for the tested flows
- Evidence: the WinForms demo and Eclipse (create and delete project, wizard, dialogs, menus) run under the headless policy. The tests assert that the mouse never moved and that no step used input. Since 2026-12-09 also: writing code into the Eclipse Java editor (its ValuePattern), saving, Run As > Java Application and reading the Console (test_create_project_add_class_and_run_it_headless). Not yet tested: editors that expose no Value or Text pattern, drag and drop.
- Last checked: 2026-12-09

## A6: Headless actions keep working with the session locked (overnight runs)
- Status: untested
- Why we believe it: pattern calls and posted window messages do not depend on the input desktop. FanaticalTest reported that reads work while locked.
- Last checked: 2026-12-09
