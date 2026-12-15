# Exporting and importing an App Model

Read this when you work on sharing an App Model between PCs: the export file, the app version it records,
and how an import merges with the local App Model. Code: `uiagent/explore/exchange.py`. Studio's
**Export** / **Import…** buttons (App Model view) and routes are in [../studio.md](../studio.md).

## Entry points

```python
from uiagent.explore.exchange import export_model, export_bytes, import_model
manifest = export_model(folder, "eclipse.zip", installed_version="")   # folder = one app's App Model
report = import_model(folder, "eclipse.zip")    # {manifest, added, upgraded, kept}; folder may be empty
```

`AppModel.at(folder)` opens an App Model by its own folder (Studio's per-app `model_dir`), where
`AppModel(app, root)` uses `<root>/<slug(app)>`.

## The file

One zip: `manifest.json`, `graph.json`, `knowledge.json`, `capabilities/*.json`, and `profile.json` and
the `online/` subtree when they exist. Not exported: the Markdown pages (re-rendered on import), `runs/`
and Scripts (they export on their own). The manifest is
`{format: "uiagent-app-model", format_version: 1, app, app_version, exported}`.

**App version**: the version the App Model was learned on. `explore()` writes `backend.app_version()`
(the exe's file version) to `graph.json`'s `app_version` on every run. If it is missing, the newest
verified Capability's `verified_on.app_version` is used, then the caller's `installed_version` (Studio
passes the registered exe's file version, `backend.file_version`), else `unknown`.

## Merge rules

Per item, by its key: States (with their Screen cards), Transitions (by `id`), Frontier items, areas,
terms, Goals, Capabilities (by name) and the online research's topics and sources (knowledge.json `online`,
[knowledge.md](knowledge.md#online-research)).

- Missing locally: added.
- Both sides have it: the imported one replaces the local one only if its Knowledge status ranks higher
  (`exchange.RANK`: unknown < pruned = unverified < seen < described < verified). A tie keeps the local
  item, so a verified item is never downgraded. A State and its Screen card travel together.
- `skipped` / `stuck` lists: union. `purpose`, `home`, `app_version`: the local value unless empty.
- `online/` pages are re-rendered from the merged `online` store; an `online/` file it doesn't render, and
  `profile.json`, are written only where the local file is missing.

Then the App Model is saved, which re-renders the Markdown tree. Items of a hand-written `graph.json` that lack what the
crawler always writes (the Eclipse sample of older versions and its exports) are completed first
(`appmodel._complete`); a Frontier item that names no State becomes unreachable, never acted on.

## Safety

Before anything is written, every member name is checked: a backslash, a drive (`:`), an absolute path or
a `..` part rejects the whole file (`ValueError`, HTTP 400). A file without the uiagent manifest, or over
256 MB uncompressed, is refused too. Capabilities are written under `slug(name)`, never under the member name.

## Tests

`tests/unit/test_explore_exchange.py`: round trip into an empty folder reproduces every file (but
`runs/`), the manifest records the learned-on version; merge keeps a verified State, Capability and card
over lower imported ones, adds new items, takes a higher-status area, re-renders the index; `online/` and
the profile travel and never overwrite; unsafe member names and non-exports are refused with nothing
written. The HTTP routes: `tests/unit/test_studio_appmodel.py`; the commands and the sample: `test_command_model.py`.
