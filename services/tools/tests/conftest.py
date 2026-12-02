import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from src import main
from src.settings import settings


class Sleeps(list):
    async def __call__(self, s: float) -> None:
        self.append(s)


@pytest.fixture
def mock_http():
    with respx.mock(assert_all_called=False) as router:
        yield router


@pytest.fixture
def sleeps():
    return Sleeps()


@pytest.fixture
def client(mock_http, sleeps, monkeypatch):
    monkeypatch.setattr(settings, "redis_url", None)
    monkeypatch.setattr(settings, "agentops_url", None)
    monkeypatch.setattr(settings, "github_token", None)
    monkeypatch.setattr(settings, "llm_api_key", None)
    layer = main.build_layer(client=httpx.AsyncClient(), sleep=sleeps)
    layer.limiter.bucket = _no_wait_bucket(layer.limiter.bucket)
    main.app.state.layer = layer
    with TestClient(main.app) as c:
        yield c
    del main.app.state.layer


def _no_wait_bucket(orig):
    """Rate limiting is unit-tested separately; here give every domain a huge bucket."""

    def bucket(key, rate, burst):
        return orig(key, 1000.0, 1000)

    return bucket
