# New Java Project

Status: described

Wizard that creates a Java project in the workspace. Opened by `Eclipse IDE › File > New > Java Project`.

## Fields

| Field | Selector | Required | Accepts / errors |
|---|---|---|---|
| Project name | `edit[label="Project name"]` | **yes** (measured: Finish enables when filled) | "A project with this name already exists." |
| Use default location | `checkbox "Use default location"` | no | checked: location is the workspace |
| Execution environment JRE | `radio "Use an execution environment JRE:"` + `combobox` | no | JavaSE-* |
| Create module-info.java file | `checkbox "Create module-info.java file"` | no | uncheck for a classic project |

## Buttons

`Next >`, `Finish` (enabled once the name is valid), `Cancel`. Finish creates files on disk: Practice only in a Sandbox.
