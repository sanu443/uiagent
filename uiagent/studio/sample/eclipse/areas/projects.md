# Projects

Status: verified

Create, delete and organise projects in the workspace.

## Screen cards

| Screen | Status | Reached by |
|---|---|---|
| [New Java Project](../screens/new-java-project.md) | described | `Eclipse IDE › File > New > Java Project` |
| [Delete Resources](../screens/delete-resources.md) | described | `Eclipse IDE › Edit > Delete` (a project selected) |
| New Java Class | seen | `Eclipse IDE › File > New > Class` |

## Capabilities

| Capability | Status | Params |
|---|---|---|
| [Create a Java project](../capabilities/create_java_project.json) | verified | `project` |
| [Delete a project](../capabilities/delete_project.json) | verified | `project` |
| Add a class | described | `project`, `package`, `class` |

## Frontier

| Item | Status | Note |
|---|---|---|
| File > Import... | unknown | allowed by profile, not explored yet |
| File > New > Interface | unknown | |
| Project > Properties | pruned | not related to Goal "project management" |
