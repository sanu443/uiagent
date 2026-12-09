import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def pytest_configure(config):
    config.addinivalue_line("markers", "desktop: drives a real application on this desktop")
    config.addinivalue_line("markers", "eclipse: needs Eclipse IDE (set UIAGENT_ECLIPSE to eclipse.exe)")
