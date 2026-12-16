"""UI Automation's own timeouts (`_uia.timeouts`, docs/limitations.md "A hung app"): set on the one client every read and
action uses, so a provider that doesn't answer ends a call in bounded time. Read back from the real COM client."""
import os
import subprocess
import sys

from uiagent import _uia

SHOW = ("from uiagent import _uia; c = _uia.IUIA().iuia.QueryInterface(_uia.U.IUIAutomation2); "
        "print(c.ConnectionTimeout, c.TransactionTimeout, _uia.timeouts())")


def settings(**env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("UIAGENT_UIA_")}
    out = subprocess.run([sys.executable, "-c", SHOW], env={**e, **env}, capture_output=True, text=True, timeout=60,
                         cwd=os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
    assert out.returncode == 0, out.stderr
    conn, trans, said = out.stdout.split(" ", 2)
    return int(conn), int(trans), said.strip()


def test_the_client_every_read_uses_has_the_documented_timeouts():
    client = _uia.IUIA().iuia.QueryInterface(_uia.U.IUIAutomation2)
    assert (client.ConnectionTimeout, client.TransactionTimeout) == (2000, 10000)
    assert _uia.timeouts() == {"connection": 2.0, "transaction": 10.0}
    assert _uia.uia() is _uia.IUIA().iuia


def test_the_timeouts_can_be_set_by_environment_and_a_bad_value_keeps_the_default():
    assert settings(UIAGENT_UIA_CONNECTION_TIMEOUT="0.5", UIAGENT_UIA_TRANSACTION_TIMEOUT="30")[:2] == (500, 30000)
    assert settings(UIAGENT_UIA_TRANSACTION_TIMEOUT="soon", UIAGENT_UIA_CONNECTION_TIMEOUT="-1")[:2] == (2000, 10000)


FOCUS = "from uiagent import _uia; print(_uia.IUIA().iuia.QueryInterface(_uia.U.IUIAutomation2).AutoSetFocus)"


def auto_set_focus(**env):
    e = {k: v for k, v in os.environ.items() if not k.startswith("UIAGENT_UIA_")}
    out = subprocess.run([sys.executable, "-c", FOCUS], env={**e, **env}, capture_output=True, text=True, timeout=60,
                         cwd=os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
    assert out.returncode == 0, out.stderr
    return out.stdout.strip()


def test_pattern_calls_do_not_set_the_focus_first_unless_asked():
    """AutoSetFocus off (ticket 10 of http-api): each pattern call 0.3 s instead of 1.8-2.3 s, and fewer focus moves."""
    assert not _uia.IUIA().iuia.QueryInterface(_uia.U.IUIAutomation2).AutoSetFocus
    assert auto_set_focus() in ("0", "False")
    assert auto_set_focus(UIAGENT_UIA_AUTO_SET_FOCUS="1") in ("1", "True")
