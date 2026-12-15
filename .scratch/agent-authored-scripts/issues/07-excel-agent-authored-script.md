# 07: Excel: an agent writes, tests and hands over the table-and-sort Script

**What to build:** The spec's Excel task done end to end through the headless Author client with the Copilot provider: the person-like conversation, the agent looking at Excel with its MCP tools (starting from the Excel App Model), trying the steps in the scratch-workbook playground, and handing over a step-list Script. The hand-verified Script from ticket 02 is the reference for what is possible; it is never pasted into the chat.

**Blocked by:** 01 (Author client), 02 (Excel app and techniques), 05 (Excel App Model)

**Status:** ready-for-agent

- [ ] The Script is Published and passed its Test run twice from a fresh start (Excel closed, scratch folder empty)
- [ ] After each run the oracle check confirms the header cells, the row order after sorting, and the saved file
- [ ] No COM or scripting API is used anywhere
- [ ] A report in this feature's runs folder, same shape as the Eclipse one, including Approvals asked and how the Sandbox check behaved on Excel
- [ ] An opt-in integration test reruns the Published Script and the oracle
- [ ] Everything the tests created is removed
