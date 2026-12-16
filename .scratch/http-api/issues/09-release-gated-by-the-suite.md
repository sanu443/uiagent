# 09: The release: build, release tests on the API, the suite gates publishing

**What to build:** Replaces exe-blackbox-tests 11. The release script tests the exact build it stages; the work PC's release tests use the API; nothing is published.

Shared decisions: [spec](../spec.md).

**Blocked by:** 04, 07, 08

**Status:** ready-for-agent

- [ ] `release-tests/run-tests.ps1` drives Studio functions through the API (`Invoke-RestMethod`, PowerShell 5.1 and 7) and target apps through the API or MCP; still no Python needed; its unit tests pass
- [ ] `publish-release.ps1` runs the black-box suite on the build it staged and stages nothing for publishing when a test fails or a required app is skipped; says whether the LLM group ran on this build
- [ ] The staged files copied to a clean folder pass the release tests
- [ ] The release guide says which tests to run when, with measured times; the manual and `docs/prompts/copilot-test.md` tell the work PC's agent to download, check checksums and run the tests
- [ ] The acceptance test (`acceptance-test.ps1`, its prompt) uses the API-first manual; one run on the last build for Notepad++ and Eclipse, result in the comments
- [ ] Publishing waits for the user's OK (not done in this ticket)
