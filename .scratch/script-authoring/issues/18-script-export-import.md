# 18: Export and import Scripts

**What to build:** export a Script to one file (step list, manifest with app + version + scope + Parameters + Capabilities used, Author Parameter files, chats only if asked). It runs with that file alone. Importing for an unregistered app asks for the app path (and Project path if Project-specific). Different app version → "not verified on this version" until a run passes.

**Blocked by:** 07, 14

**Status:** done

- [x] Export → import into a clean Studio → run against the fake app gives the same result
- [x] Chats are excluded unless requested

**Done:** `uiagent/studio/exchange.py`; routes `GET .../scripts/<sid>/export` and `POST /api/scripts/import`
(409 `needs_app` / `needs_project`); CLI `py -m uiagent run-script x.zip`; UI: Revisions → Export, app menu →
Import a Script…; `not_verified_on_version` on the Script and its published revision. Tests:
`tests/unit/test_studio_exchange.py`. Docs: docs/studio.md "Export and import".
