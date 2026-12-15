"""The commands' client (uiagent/studio/client.py): files, event streams and errors, against a Studio server."""
import socket
import threading

import pytest

from uiagent.studio.client import ApiError, Client, EngineError

from .fakeprovider import FakeProvider
from .test_explore_exchange import learned
from .test_studio import dirs  # noqa: F401 - fixture
from .test_studio_chats import Studio


@pytest.fixture
def client(dirs):  # noqa: F811
    s = Studio(FakeProvider())
    yield Client(s.base)
    s.httpd.shutdown()


def test_files_go_both_ways(client, tmp_path):
    a = client.post("/api/apps", body={"name": "One", "model_dir": str(learned(tmp_path / "learned"))})
    b = client.post("/api/apps", body={"name": "Two"})
    data = client.download("/api/apps/{}/model/export", a["id"])
    assert data[:2] == b"PK"
    client.upload("/api/apps/{}/model/import", b["id"], data=data)
    assert client.get("/api/apps/{}/page", b["id"], query={"path": "index.md"})["text"].startswith("# ")


def test_a_job_is_followed_to_its_end(client):
    a = client.post("/api/apps", body={"name": "One"})
    job = client.post("/api/apps/{}/explore", a["id"], body={"mode": "survey"})["job"]
    client.post("/api/apps/{}/jobs/{}/cancel", a["id"], job["id"])
    seen = []
    client.follow("/api/apps/{}/jobs/{}/events", a["id"], job["id"], on_event=seen.append)
    assert seen[-1]["type"] == "done"


def test_a_value_stays_one_part_of_the_path_and_a_refusal_carries_the_answer(client):
    with pytest.raises(ApiError) as e:
        client.get("/api/apps/{}/model", "a/b c")
    assert e.value.status == 404 and "unknown app" in e.value.data["error"]


def test_a_stream_cut_off_in_the_middle_is_an_error():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen()

        def serve():
            conn, _ = srv.accept()
            while not conn.recv(65536).endswith(b"{}"):
                pass
            conn.sendall(b'HTTP/1.1 200 OK\r\nConnection: close\r\n\r\ndata: {"type": "text", "text": "Hel"}\n\n')
            conn.close()
        threading.Thread(target=serve, daemon=True).start()
        seen = []
        with pytest.raises(EngineError, match="went away"):
            Client(f"http://127.0.0.1:{srv.getsockname()[1]}").stream("/api/x", body={}, on_event=seen.append)
    assert seen == [{"type": "text", "text": "Hel"}]
