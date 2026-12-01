from collections.abc import AsyncIterator
from datetime import UTC, datetime

from ..models import RawItem
from ..toolclient import ToolClient


class Source:
    name: str = ""

    def __init__(self, tools: ToolClient):
        self.tools = tools

    def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        raise NotImplementedError


def from_unix(ts: int | float | None) -> datetime | None:
    return datetime.fromtimestamp(ts, UTC) if ts else None


def from_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00"))
