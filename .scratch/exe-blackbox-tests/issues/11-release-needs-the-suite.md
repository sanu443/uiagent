# 11: A release needs the suite

**What to build:** The release script tests the exact exe it publishes, and the open acceptance run is finished.

Shared decisions: [spec](../spec.md).

**Blocked by:** 02 (One meaning of "headless"), 09 (The rest of Studio), 10 (An LLM plays the user), 12 (Release tests for the work PC), 13 (The Studio exe in the release), 16 (Connecting to Copilot), 17 (The manual covers every headless function), 18 (A job never takes the user's own app)

**Status:** wontfix — replaced by the http-api spec ([../../http-api/spec.md](../../http-api/spec.md), "What happens to the earlier spec")

- [ ] The release script runs the suite on the exe it built and publishes nothing if a test fails or is skipped
- [ ] It says whether the LLM tests ran on this build and with what result
- [ ] The full acceptance test passes on the last build for both Notepad++ and Eclipse, which closes headless-parity ticket 10
- [ ] The release guide says which tests to run when, with measured times
- [ ] The test map and the root instructions lead to the suite
- [ ] The release holds `uiagent.exe`, `AGENT_MANUAL.md`, `uiagent-tests.zip` and the checksums; the staged files themselves, copied to a clean folder, pass the release tests before anything is published
- [ ] The manual and `docs/prompts/copilot-test.md` tell the work PC's agent to download all of them, check the checksums and run the tests
- [ ] Publishing waits for the user's OK
