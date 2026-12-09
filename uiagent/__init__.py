"""uiagent: agent-friendly Windows UI automation over the UI Automation tree."""
__version__ = "0.1.0"


def Session(*args, **kwargs):  # noqa: N802 - convenience re-export without importing COM at package import
    from .session import Session as _S
    return _S(*args, **kwargs)
