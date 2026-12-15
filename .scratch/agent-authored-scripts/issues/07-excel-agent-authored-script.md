# 07: Excel: an agent writes, tests and hands over the table-and-sort Script

**What to build:** The spec's Excel task done end to end through the headless Author client with the Copilot provider: the person-like conversation, the agent looking at Excel with its MCP tools (starting from the Excel App Model), trying the steps in the scratch-workbook playground, and handing over a step-list Script. The hand-verified Script from ticket 02 is the reference for what is possible; it is never pasted into the chat.

**Blocked by:** 01 (Author client), 02 (Excel app and techniques), 05 (Excel App Model)

**Status:** ready-for-agent

- [x] The Script is Published and passed its Test run twice from a fresh start (Excel closed, scratch folder empty)
- [x] After each run the oracle check confirms the header cells, the row order after sorting, and the saved file
- [x] No COM or scripting API is used anywhere
- [x] A report in this feature's runs folder, same shape as the Eclipse one, including Approvals asked and how the Sandbox check behaved on Excel
- [ ] An opt-in integration test reruns the Published Script and the oracle (written: `tests/integration/test_excel_authored.py`; not yet run to the end)
- [x] Everything the tests created is removed

## Comments

2026-12-15. Report: [runs/excel-07.md](../runs/excel-07.md).

- **Provider changed by the user's decision:** on this home PC Studio chats use Claude; Copilot stays the corporate
  target. Two Copilot attempts failed, on uiagent bugs and the model's choices. The logs show Copilot itself was
  configured correctly (gpt-5.6-luna, account default).
- The Claude chat (2 turns, 0 approvals) handed over revision 2 of `employee-table-create-sort-and-save`. It passed
  two Studio Test runs (70.9 s, 71.1 s), each followed by an oracle "everything there", and was Published at 14:37.
  Script and chat: `workspace/apps/excel/scripts/employee-table-create-sort-and-save/`.
- **Sandbox on Excel:** Excel's title never names the playground folder. Since ea57f9a Studio remembers the
  instance it started on the playground Project, so the chat ran as `sandbox` with no approvals.
- Fixes (general, test first): a4fc3f5, 14550df, a5939a4, ea57f9a, 3060cc7, 6f0175d, 46657df, 7e7fac0.
- **Stopped at the user's request** before the integration test finished. Left: run it once, and look into
  Copilot's "dropped events" warning (see the report).
