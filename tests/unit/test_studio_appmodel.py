"""Studio: App Model export/import through the HTTP API (ticket 19). The merge itself: test_explore_exchange.py."""
import json
import urllib.error
import urllib.request

from .test_explore_exchange import learned, tree
from .test_studio import call, dirs, server  # noqa: F401  (fixtures)


def raw(base, method, path, data=None, headers=None):
    req = urllib.request.Request(base + path, method=method, data=data, headers={"X-Studio": "1", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_export_then_import_into_another_app_reproduces_the_app_model(server, tmp_path):
    src = learned(tmp_path / "learned")
    a = call(server, "POST", "/api/apps", {"name": "Fake", "model_dir": str(src)})[1]
    b = call(server, "POST", "/api/apps", {"name": "Fake copy", "model_dir": str(tmp_path / "copy")})[1]

    code, headers, data = raw(server, "GET", f"/api/apps/{a['id']}/model/export")
    assert code == 200 and headers.get_content_type() == "application/zip"
    assert "attachment" in headers["Content-Disposition"] and headers["X-App-Version"] == "1.0"

    assert raw(server, "POST", f"/api/apps/{b['id']}/model/import", data, {"X-Studio": ""})[0] == 403
    code, _, body = raw(server, "POST", f"/api/apps/{b['id']}/model/import", data,
                        {"Content-Type": "application/zip"})
    rep = json.loads(body)
    assert code == 200 and rep["manifest"]["app_version"] == "1.0" and rep["added"] > 0
    assert tree(tmp_path / "copy") == tree(src)

    code, _, body = raw(server, "POST", f"/api/apps/{b['id']}/model/import", b"not a zip")
    assert code == 400 and "not an App Model export" in json.loads(body)["error"]
