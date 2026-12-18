# Resources

## Primary (checked 2026-12-18: each page loads and says what is quoted in the lessons)

- Microsoft Learn, [UI Automation (Win32)](https://learn.microsoft.com/en-us/windows/win32/winauto/entry-uiauto-win32):
  what UIA is; providers and clients.
- Microsoft Learn, [UI Automation Control Patterns Overview](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-controlpatternsoverview):
  what a pattern is (Invoke for buttons, …). Lesson 1, 2.
- Microsoft Learn, [Caching UI Automation Properties and Control Patterns](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-cachingforclients):
  why one cached request beats a call per property. **Best single read for Lesson 1.**
- Microsoft Learn, [Security Considerations for Assistive Technologies](https://learn.microsoft.com/en-us/windows/win32/winauto/uiauto-securityoverview):
  integrity levels; why elevated apps can't be automated from a normal process. Lesson 4.
- Microsoft Learn, [WM_COMMAND](https://learn.microsoft.com/en-us/windows/win32/menurc/wm-command) and
  [WM_CHAR](https://learn.microsoft.com/en-us/windows/win32/inputdev/wm-char): the messages behind `menu` and `type`. Lesson 2.
- pywinauto, [Getting Started Guide](https://pywinauto.readthedocs.io/en/latest/getting_started.html): the `win32`
  and `uia` backends and which toolkits each covers.
- pywinauto, [UIAWrapper reference](https://pywinauto.readthedocs.io/en/latest/code/pywinauto.controls.uiawrapper.html).

## The project's own evidence (in this repo)

- `README.md` ("What pywinauto gives, and what uiagent adds", Selectors, Input policy, Limits)
- `docs/workflow.md`: the 8 steps of one `ui_act`; the fast and slow loops
- `docs/limitations.md` and `ASSUMPTIONS.md`: every drawback, dated and measured
- `docs/adr/0003-script-is-a-step-list.md`, `docs/adr/0006-ask-the-cheapest-source-that-can-tell.md`
- `docs/roadmap.md`: Demonstrations, ideas borrowed from UFO²

## Tools

- [Accessibility Insights for Windows](https://accessibilityinsights.io/docs/windows/overview/): see the UIA tree
  uiagent reads (also Inspect.exe, FlaUInspect).

## Community (for wisdom)

- [pywinauto GitHub issues](https://github.com/pywinauto/pywinauto/issues): real reports of what UIA does on real apps.
