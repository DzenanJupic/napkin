"""Viewer protocol over a real WebSocket (Starlette test client)."""

import pytest
from starlette.testclient import TestClient

from napkin.web import create_app


@pytest.fixture
def client(runtime, tmp_path):
    app = create_app(runtime.hub, tmp_path / "no-viewer", runtime.exporter.files_dir)
    with TestClient(app) as client:
        yield client


def test_unknown_session_is_refused(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as info:
        with client.websocket_connect("/ws?s=wrong") as ws:
            ws.receive_json()
    assert info.value.code == 4404


def test_snapshot_then_events(client, runtime):
    import anyio

    anyio.run(runtime.session.show, "kind: pinout\nid: esp\npart: esp32-c3-supermini")
    with client.websocket_connect("/ws?s=tok") as ws:
        board = ws.receive_json()
        assert board["t"] == "board"
        (item,) = board["items"]
        assert item["id"] == "esp" and "data-napkin-id='GPIO9'" in item["svg"]
        assert item["info"]["GPIO9"]["summary"].startswith("strapping pin")
        ws.send_json({"t": "select", "ids": ["esp/GPIO9"]})
        ws.send_text("not json")
        ws.send_json({"t": "ask", "text": "what's special about this one?"})
    state = runtime.session.state()
    assert "- selected esp/GPIO9" in state and "asked:" in state


def test_viewer_not_built_page(client):
    response = client.get("/")
    assert response.status_code == 503 and "npm" in response.text


def test_health(client):
    assert client.get("/healthz").json()["ok"] is True
