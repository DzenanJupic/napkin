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


def test_pairing_link_and_qr(runtime, tmp_path):
    from napkin.pairing import LOCAL_ONLY, pair_routes

    for reachable, note in ((False, LOCAL_ONLY), (True, None)):
        app = create_app(runtime.hub, tmp_path, routes=pair_routes(runtime.hub, reachable))
        with TestClient(app) as c:
            info = c.get("/api/pair?s=tok").json()
            assert info["url"] == "http://localhost:8765/#tok" and info["note"] == note
            assert info["qr"].startswith("<svg") and "viewBox" in info["qr"]
            assert c.get("/api/pair?s=nope").status_code == 404


def test_napkin_pair_finds_the_server_for_this_directory(tmp_path, monkeypatch, capsys):
    import os

    from napkin import cli, pairing

    monkeypatch.setenv("NAPKIN_STATE", str(tmp_path))
    assert cli.main(["pair"]) == 1
    project = tmp_path / "project"
    (project / "sub").mkdir(parents=True)
    monkeypatch.chdir(project)
    mine = pairing.register("http://192.168.1.5:8765/#mine")
    other = tmp_path / "run" / "1.json"  # pid 1 is alive (init) but started elsewhere, later
    other.write_text('{"pid": 1, "url": "http://x:1/#other", "cwd": "/elsewhere", "started": 9e9}')
    (tmp_path / "run" / "999999.json").write_text(
        '{"pid": 999999, "url": "u", "cwd": "/", "started": 0}')  # not running
    monkeypatch.chdir(project / "sub")
    assert cli.main(["pair"]) == 0
    out = capsys.readouterr().out
    assert out.rstrip().endswith("http://192.168.1.5:8765/#mine") and "█" in out
    assert not (tmp_path / "run" / "999999.json").exists()
    assert pairing.pick(pairing.running(), "/elsewhere/x")["url"].endswith("#other")
    mine.unlink()
    assert os.getpid() not in [e["pid"] for e in pairing.running()]
