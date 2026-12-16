# Eclipse IDE

Status: described

Java IDE (SWT). Main window "Eclipse IDE" with a native Win32 menu bar, so menus run without input. Work happens
in a **workspace** folder holding **projects**; the Package Explorer shows them as a tree.

## Areas

| Area | Open it when the task is about |
|---|---|
| [Projects](areas/projects.md) | creating, deleting, importing projects; packages and classes inside them |
| [Run](areas/run.md) | running a Java class, reading the Console |
| [Preferences](areas/preferences.md) | workspace and Java settings (Window > Preferences) |

## Terms

| Term | Meaning |
|---|---|
| Workspace | the folder Eclipse starts on (`-data <dir>`); the Sandbox is a scratch workspace |
| Perspective | a saved layout of views (Java, Debug) |
| Package Explorer | the tree view of projects and their files |

## Goals

- `verified` project management: create/remove projects
- `described` add a class to a project and run it
- `unknown` import an existing Maven project
