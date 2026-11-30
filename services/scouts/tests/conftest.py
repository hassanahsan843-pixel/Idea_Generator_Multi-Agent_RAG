import pytest

from src.store import DbSink, metadata
from src.toolclient import SourceError


class FakeTools:
    """Stands in for M5. `routes` maps a URL to a list of responses (or exceptions) served in order."""

    def __init__(self, routes: dict):
        self.routes = {k: list(v) for k, v in routes.items()}
        self.calls: list[tuple[str, dict]] = []

    async def get_json(self, url, params=None):
        self.calls.append((url, params or {}))
        queue = self.routes.get(url)
        if not queue:
            raise SourceError(f"no fake response for {url}")
        resp = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(resp, Exception):
            raise resp
        return resp

    async def post_json(self, url, body):
        return await self.get_json(url, body)


@pytest.fixture
def sink(tmp_path):
    s = DbSink(f"sqlite:///{tmp_path / 'kb.db'}")
    metadata.create_all(s.engine)
    return s
