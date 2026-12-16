# 18: A job never takes the user's own app

**What to build:** Work that an engine does by itself (an Exploration or Survey, a chat's agent acting, a Script run started through the engine) never attaches to an app the user has open on their own desktop, and never starts an app with the user's own settings, unless the user said so explicitly.

Shared decisions: [spec](../spec.md). Found by ticket 07: an engine started by a command runs on the user's desktop; a Survey through it attached to the user's open Notepad++, and without a playground Project it started Notepad++ plainly with the user's settings, ignoring `profile.json`. One such Notepad++ was left running on the user's desktop.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] A job that would attach to an app open on the user's desktop stops before touching it, with exit 2 (or the page's question) naming the flags that answer it, the same way `test` does today (`--use-open`, `--new-instance`, `--background`)
- [x] A job that starts an app uses the app's profile (its own settings, a playground Project) or says why it can't, and never the user's settings silently
- [x] An engine started by a command from a background context runs its jobs on the hidden desktop; how an engine's desktop is chosen and shown (`engine status`) is documented
- [x] `chat new APP --playground` without a playground Project names `project import APP FOLDER --playground` instead of an HTTP route
- [x] Unit tests on faked desktops cover each case; a black-box test shows that a Survey with the user's Notepad++ open leaves it alone (the test opens its own "user" Notepad++ with its own settings as the stand-in)
- [x] The manual's EXPLORATION, BACKGROUND and RULES FOR THE AGENT sections, `docs/background.md` and the limitations guide say it

## Comments

**Built** (2026-12-16, branch `exe-blackbox-tests-18`). Guide: `docs/background.md` "Which desktop an engine is on" and
"Jobs never take the user's app"; code `studio/runs.py` `guard` / `UsersApp` / `own_settings` / `running_here`,
`studio/jobs.py` `_asks` / `default_backend`.

Decisions (no user available):
- The rule is per request, not per engine: whatever started the engine, a request that would go into a copy open on the
  engine's own desktop, when that is the user's (not the hidden one), is 409 `{already_open, user_desktop}` until
  `use_open`. Commands: `--use-open` on `operator run`, `script test-run`, `author test-run`, `python run`,
  `explore plan|start` (exit 2, answer `--use-open`, the text also names `--background`).
- Studio's Run and Test buttons always send `use_open`: the user pressed Run in front of their own app, the established
  Studio workflow. The page's Explore Start asks with a confirm (it clicks through every dialog) for `user_desktop`,
  `already_open` and `no_playground`.
- "Uses the app's profile" is for Explorations: a closed app starts on its playground Project, else with the profile's
  `new_instance` command line (also without `--new-instance`; this changed `test_a_background_exploration_starts_the_app_there`,
  which expected a plain start), else 409 `no_playground` / exit 2 naming `--real` and `project import APP FOLDER --playground`.
  A Script run that starts a closed app still starts it plainly or on its Project: that is what the Operator asked for
  (Test runs keep their own playground question).
- Chats are not changed: their agent reads the attached app freely and every change waits for the user's Approval (`ask`)
  unless the app shows the playground (sandbox, pinned to Studio's own instance). Written in the limitations guide.
- "From a background context": a command with `--background` (now also `explore plan|start`) or a process on the hidden
  desktop starts the engine there; any other command where it runs. Commands are not moved to the hidden desktop by
  default: the Studio window and existing flows rely on an engine on the user's desktop.
- The guard knows the app by process/exe name, so another copy of the same program (the stand-in, or the real user's
  copy) triggers it: the black-box test doesn't depend on whether the user's own Notepad++ is open.

Seen: unit suite `973 passed`; black-box group `users_app` on the committed build (265971c): `2 passed in 118.13s`
(stand-in on the user's desktop: question with the engine there, question with the engine hidden, `--real` question without
own settings, then a 2-action Survey in its own copy on the hidden desktop; stand-in's title and settings unchanged). The
user's own Notepad++ (pid 20936) was open throughout and is still open with the same title.

**Bundled profiles** (after the orchestrator's review: box 2 was unticked until this held). The bundled Notepad++ profile's
`new_instance` had no `-settingsDir`, so a new instance shared the user's settings. Now:
- `${own_settings}` in a profile command line (`runs.expand`, used by `new_instance`, `open_project`, `--new-instance`) is
  `<data folder>\app-settings\<app id>`, made on first use with the profile's `own_settings_files`.
- Notepad++: `-multiInst -nosession -settingsDir=${own_settings}`, `config.xml` without the update check.
- Excel: `"shares_user_settings": true` (no switch for another settings place): an Exploration without a playground asks
  (`--real`); `--new-instance` and its playground still use `/x`.
- Eclipse, Windows Notepad, Settings: no `new_instance`, so an Exploration without a playground asks. Eclipse on a playground
  (`-data`) still writes to its install's `configuration` folder; not moved, since real Projects start the same way
  (limitations guide).
- Unit tests `test_the_bundled_*` in `tests/unit/test_background.py`; the `users_app` group now checks the Survey's own
  Notepad++ command line names `-settingsDir=<Box data>\studio\app-settings\notepad` and not the stand-in's folder.
- Seen on the build f53ad4e: unit suite `976 passed`; `users_app` `2 passed in 116.14s`. The user's Notepad++ (pid 20936) is
  still open, unchanged.
