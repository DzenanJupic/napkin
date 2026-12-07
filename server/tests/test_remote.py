"""The remote server: streamable HTTP, the access key, OAuth, named boards,
and boards that survive a restart. Runs `napkin serve --http` for real."""

import base64
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
from contextlib import contextmanager
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.testclient import TestClient

KEY = "test-key-0123456789"


@contextmanager
def remote(state, *extra, key=KEY):
    env = {**os.environ, "NAPKIN_STATE": str(state), "NAPKIN_KEY": key}
    proc = subprocess.Popen([sys.executable, "-m", "napkin", "serve", "--http", "--port", "0",
                             *extra], env=env, stderr=subprocess.PIPE, text=True)
    try:
        lines = []
        for line in proc.stderr:
            lines.append(line)
            if m := re.search(r"MCP: (\S+)/mcp", line):
                base = m.group(1)
            if "viewer of board main" in line:
                break
        else:
            pytest.fail("server did not start:\n" + "".join(lines))
        yield base, "".join(lines)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def text(result):
    assert not result.is_error, result
    return "".join(c.text for c in result.content)


def client(url, token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return Client(streamable_http_client(url, http_client=httpx2.AsyncClient(headers=headers)))


@pytest.fixture
def state(tmp_path):
    return tmp_path / "state"


async def test_key_boards_and_restart(state):
    with remote(state) as (base, log):
        assert KEY not in log  # a key from the environment is never printed
        async with client(f"{base}/mcp", KEY) as c:
            shown = text(await c.call_tool("napkin_show", {"spec": "kind: math\nid: m\ntex: x^2"}))
            assert shown.startswith("shown: m")
            main = re.search(r"link: (\S+)", shown).group(1)
            exported = text(await c.call_tool("napkin_export", {"target": "m", "format": "md"}))
            assert exported.startswith("url: ") and str(state) not in exported
            refused = text(await c.call_tool("napkin_export", {"path": "/tmp/x.svg"}))
            assert "cannot write files" in refused
        async with client(f"{base}/mcp?board=lab", KEY) as c:
            lab = re.search(r"link: (\S+)", text(await c.call_tool(
                "napkin_show", {"spec": "kind: math\nid: n\ntex: y"}))).group(1)
        assert main != lab and main.startswith(base + "/#")
        bad = httpx2.post(f"{base}/mcp", json={}, headers={"Authorization": "Bearer nope"})
        assert bad.status_code == 401 and "resource_metadata" in bad.headers["www-authenticate"]
        with httpx2.Client(base_url=base) as h:  # what a bridge asks to embed a board
            key = {"Authorization": f"Bearer {KEY}"}
            assert h.get("/api/board", params={"name": "lab"}, headers=key).json() == {
                "board": "lab", "url": lab}
            assert h.get("/api/board", headers=key).json()["url"] == main
            assert h.get("/api/board", params={"name": "lab"}).status_code == 401
            assert h.get("/api/board", params={"name": "a/b"}, headers=key).status_code == 400
        async with client(f"{base}/mcp?board=lab&inline=1", KEY) as c:  # an app embeds it
            shown = text(await c.call_tool("napkin_show", {"spec": "kind: math\nid: o\ntex: z"}))
            assert shown == "shown: o"  # no viewer link to hand out
        with httpx2.Client(base_url=base) as h:  # what the app then shows in its chat
            view = h.get("/api/board", params={"name": "lab", "view": "1", "ids": "o"},
                         headers=key).json()
            assert view["t"] == "board" and [i["id"] for i in view["items"]] == ["o"]
            everything = h.get("/api/board", params={"name": "lab", "view": "1"}, headers=key)
            assert [i["id"] for i in everything.json()["items"]] == ["n", "o"]
    with remote(state) as (base, _):  # same state: same links, boards restored
        async with client(f"{base}/mcp", KEY) as c:
            assert text(await c.call_tool("napkin_state", {})) == "selection: none\nno new events"
        token = main.split("#")[1]
        with httpx2.Client() as h:
            assert h.get(f"{base}/healthz").json()["sessions"] == 2
        assert (state / "boards" / f"{token}.md").read_text().count("```math") == 1


def test_board_names_are_checked(state):
    from napkin.boards import Boards
    from napkin.session import Hub

    boards = Boards(Hub(None), b"s" * 32, "https://napkin.example")
    assert boards.get(None).url == boards.get("main").url
    with pytest.raises(ValueError, match="bad board name"):
        boards.get("../etc")


async def test_oauth_login_flow(state):
    with remote(state) as (base, _):
        h = httpx2.Client(base_url=base)
        meta = h.get("/.well-known/oauth-protected-resource/mcp").json()
        assert meta["authorization_servers"] == [base]
        assert h.get("/.well-known/oauth-authorization-server").json()["registration_endpoint"]
        reg = h.post("/register", json={"redirect_uris": ["https://client.example/cb"],
                                        "client_name": "Claude", "token_endpoint_auth_method":
                                        "none"}).json()
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        auth = h.get("/authorize", params={
            "response_type": "code", "client_id": reg["client_id"], "state": "xyz",
            "redirect_uri": "https://client.example/cb", "code_challenge": challenge,
            "code_challenge_method": "S256"})
        login = auth.headers["location"]
        assert login.startswith(f"{base}/login?request=")
        page = h.get(login)
        assert "Allow <b>Claude</b>" in page.text
        request = parse_qs(urlsplit(login).query)["request"][0]
        wrong = h.post("/login", data={"request": request, "key": "guess"})
        assert wrong.status_code == 401 and "not the access key" in wrong.text
        ok = h.post("/login", data={"request": request, "key": KEY})
        back = parse_qs(urlsplit(ok.headers["location"]).query)
        assert back["state"] == ["xyz"]
        tokens = h.post("/token", data={
            "grant_type": "authorization_code", "code": back["code"][0],
            "redirect_uri": "https://client.example/cb", "client_id": reg["client_id"],
            "code_verifier": verifier}).json()
        async with client(f"{base}/mcp", tokens["access_token"]) as c:
            assert "math:" in text(await c.call_tool("napkin_catalog", {}))
        refreshed = h.post("/token", data={
            "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
            "client_id": reg["client_id"]}).json()
        assert refreshed["access_token"] != tokens["access_token"]
        stored = json.loads((state / "oauth.json").read_text())
        assert tokens["access_token"] not in json.dumps(stored)  # hashed at rest
    with remote(state) as (base, _):  # tokens survive a restart
        async with client(f"{base}/mcp", refreshed["access_token"]) as c:
            assert "math:" in text(await c.call_tool("napkin_catalog", {}))


def test_open_access_only_on_loopback(state):
    env = {**os.environ, "NAPKIN_STATE": str(state)}
    done = subprocess.run([sys.executable, "-m", "napkin", "serve", "--http", "--open",
                           "--host", "0.0.0.0", "--port", "0"], env=env, capture_output=True,
                          text=True, timeout=30)
    assert done.returncode != 0 and "only allowed on a loopback" in done.stderr


def test_login_page_without_request(runtime, tmp_path):
    from napkin.auth import KeyAuth
    from napkin.web import create_app, login_routes

    auth = KeyAuth(KEY, "http://localhost", tmp_path / "oauth.json")
    app = create_app(runtime.hub, tmp_path, routes=login_routes(auth))
    with TestClient(app) as c:
        assert c.get("/login?request=nope").status_code == 400
