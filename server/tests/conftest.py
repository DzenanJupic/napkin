import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session", autouse=True)
def _cache(tmp_path_factory):
    """One TeX cache per test run: the format builds once, figures compile fresh."""
    os.environ["NAPKIN_CACHE"] = str(tmp_path_factory.mktemp("cache"))


@pytest.fixture(scope="session")
def env(_cache):
    from napkin.app import make_env

    return make_env()


@pytest.fixture
def runtime(env):
    from napkin.app import make_runtime

    return make_runtime("http://localhost:8765/#tok", "tok", env)


@pytest.fixture
def session(runtime):
    return runtime.session


class FakeViewer:
    """Records what the server sends; optionally acks renders like the browser."""

    def __init__(self, session=None, errors=None):
        self.messages = []
        self.session = session
        self.errors = errors or {}

    async def send(self, message):
        self.messages.append(message)
        if self.session and message.get("t") == "upsert":
            item = message["item"]
            await self.session.handle(self, {"t": "rendered", "id": item["id"], "rev": item["rev"],
                                             "error": self.errors.get(item["id"])})


@pytest.fixture
def viewer_cls():
    return FakeViewer
