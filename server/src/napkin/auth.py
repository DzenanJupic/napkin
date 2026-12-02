"""Who may use a remote napkin: one access key.

Clients that can send headers (Claude Code, a headless bridge, curl) send the
key as `Authorization: Bearer <key>`. Clients that only speak OAuth (claude.ai
connectors) register themselves, send the user to `/login`, where the user
types the key once, and get tokens of their own. Tokens are stored hashed.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

log = logging.getLogger(__name__)

ACCESS_TTL = 30 * 24 * 3600  # s; a connector should not log out every hour
REFRESH_TTL = 365 * 24 * 3600
CODE_TTL = 300
LOGIN_TTL = 900
KEY_CLIENT = "key"  # the client id of requests that send the key itself


def load_key(path: Path) -> tuple[str, bool]:
    """The access key from `NAPKIN_KEY` or `path`, created if missing.
    Returns (key, created)."""
    if env := os.environ.get("NAPKIN_KEY", "").strip():
        return env, False
    try:
        if key := path.read_text().strip():
            return key, False
    except OSError:
        pass
    key = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")
    return key, True


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class Login:
    """An authorization request waiting for the user to type the key."""

    client_id: str
    client_name: str
    params: AuthorizationParams
    expires_at: float


class KeyAuth:
    """An OAuth authorization server whose only credential is the access key
    (implements `OAuthAuthorizationServerProvider`)."""

    def __init__(self, key: str, issuer: str, store: Path):
        self.key = key
        self.issuer = issuer.rstrip("/")
        self.store = store
        self.logins: dict[str, Login] = {}
        self.codes: dict[str, AuthorizationCode] = {}
        data = self._read()
        self.clients: dict[str, dict[str, Any]] = data.get("clients", {})
        self.tokens: dict[str, dict[str, Any]] = data.get("tokens", {})

    # -- persistence -------------------------------------------------------------

    def _read(self) -> dict[str, Any]:
        try:
            return json.loads(self.store.read_text())
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        now = time.time()
        self.tokens = {h: t for h, t in self.tokens.items() if t["expires_at"] > now}
        self.store.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.store.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"clients": self.clients, "tokens": self.tokens}, f)
        tmp.replace(self.store)

    # -- the key ---------------------------------------------------------------------

    def is_key(self, candidate: str) -> bool:
        return hmac.compare_digest(candidate.encode(), self.key.encode())

    # -- clients ---------------------------------------------------------------------

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        raw = self.clients.get(client_id)
        return OAuthClientInformationFull.model_validate(raw) if raw else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        self.clients[client_info.client_id] = client_info.model_dump(mode="json",
                                                                     exclude_none=True)
        self._save()

    # -- authorization: the login page -------------------------------------------------

    async def authorize(self, client: OAuthClientInformationFull,
                        params: AuthorizationParams) -> str:
        now = time.time()
        self.logins = {k: v for k, v in self.logins.items() if v.expires_at > now}
        request = secrets.token_urlsafe(24)
        self.logins[request] = Login(client.client_id, client.client_name or "an app", params,
                                     now + LOGIN_TTL)
        return f"{self.issuer}/login?request={request}"

    def login(self, request: str) -> Login | None:
        login = self.logins.get(request)
        return login if login and login.expires_at > time.time() else None

    async def approve(self, request: str, key: str) -> str | None:
        """The redirect back to the client if `key` is right, else None."""
        login = self.login(request)
        if login is None:
            return None
        if not self.is_key(key):
            await asyncio.sleep(1)  # slow down guessing
            return None
        del self.logins[request]
        code = secrets.token_urlsafe(32)
        params = login.params
        self.codes[code] = AuthorizationCode(
            code=code, scopes=params.scopes or [], expires_at=time.time() + CODE_TTL,
            client_id=login.client_id, code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource)
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    async def load_authorization_code(self, client: OAuthClientInformationFull,
                                      authorization_code: str) -> AuthorizationCode | None:
        code = self.codes.get(authorization_code)
        if code is None or code.client_id != client.client_id or code.expires_at < time.time():
            return None
        return code

    async def exchange_authorization_code(self, client: OAuthClientInformationFull,
                                          authorization_code: AuthorizationCode) -> OAuthToken:
        if self.codes.pop(authorization_code.code, None) is None:
            raise TokenError("invalid_grant", "authorization code already used")
        return self._issue(client.client_id, authorization_code.scopes,
                           authorization_code.resource)

    # -- tokens ------------------------------------------------------------------------

    def _issue(self, client_id: str, scopes: list[str], resource: str | None) -> OAuthToken:
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = time.time()
        common = {"client_id": client_id, "scopes": scopes, "resource": resource}
        self.tokens[_hash(access)] = {**common, "kind": "access", "expires_at": now + ACCESS_TTL,
                                      "pair": _hash(refresh)}
        self.tokens[_hash(refresh)] = {**common, "kind": "refresh",
                                       "expires_at": now + REFRESH_TTL, "pair": _hash(access)}
        self._save()
        return OAuthToken(access_token=access, expires_in=ACCESS_TTL, refresh_token=refresh,
                          scope=" ".join(scopes) or None)

    def _lookup(self, token: str, kind: str) -> dict[str, Any] | None:
        entry = self.tokens.get(_hash(token))
        if entry is None or entry["kind"] != kind or entry["expires_at"] < time.time():
            return None
        return entry

    async def load_refresh_token(self, client: OAuthClientInformationFull,
                                 refresh_token: str) -> RefreshToken | None:
        entry = self._lookup(refresh_token, "refresh")
        if entry is None or entry["client_id"] != client.client_id:
            return None
        return RefreshToken(token=refresh_token, client_id=entry["client_id"],
                            scopes=entry["scopes"], expires_at=int(entry["expires_at"]),
                            resource=entry.get("resource"))

    async def exchange_refresh_token(self, client: OAuthClientInformationFull,
                                     refresh_token: RefreshToken,
                                     scopes: list[str]) -> OAuthToken:
        self._revoke(_hash(refresh_token.token))
        return self._issue(client.client_id, scopes or refresh_token.scopes,
                           refresh_token.resource)

    async def load_access_token(self, token: str) -> AccessToken | None:
        if self.is_key(token):
            return AccessToken(token=token, client_id=KEY_CLIENT, scopes=[])
        entry = self._lookup(token, "access")
        if entry is None:
            return None
        return AccessToken(token=token, client_id=entry["client_id"], scopes=entry["scopes"],
                           expires_at=int(entry["expires_at"]), resource=entry.get("resource"))

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        if token.client_id != KEY_CLIENT:
            self._revoke(_hash(token.token))

    def _revoke(self, token_hash: str) -> None:
        entry = self.tokens.pop(token_hash, None)
        if entry:
            self.tokens.pop(entry["pair"], None)
            self._save()
