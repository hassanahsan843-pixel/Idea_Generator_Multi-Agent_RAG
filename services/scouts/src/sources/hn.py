"""Hacker News through the official Algolia HN Search API (https://hn.algolia.com/api).

Products: "Show HN" and "Launch HN" stories. Complaints: passages about a topic that ask for something missing.
"""

import time
from collections.abc import AsyncIterator
from datetime import date

from ..models import RawItem
from .base import Source, from_unix
from .passage import CUES, TOPICS, passage

API = "https://hn.algolia.com/api/v1"
ITEM = "https://news.ycombinator.com/item?id={}"

class HackerNewsSource(Source):
    name = "hackernews"

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        if query:  # on-demand deep search: relevance search on stories and comments
            async for it in self._search(query, limit):
                yield it
            return
        products = int(limit * 0.6)
        n = 0
        async for it in self._show_hn(products):
            n += 1
            yield it
        async for it in self._complaints(limit - n):
            yield it

    async def _show_hn(self, limit: int) -> AsyncIterator[RawItem]:
        """Walk backwards in time through Show HN stories with some traction (points >= 5)."""
        cursor = int(time.time())
        seen = 0
        while seen < limit:
            data = await self.tools.get_json(f"{API}/search_by_date", {
                "tags": "show_hn",
                "numericFilters": f"points>=5,created_at_i<{cursor}",
                "hitsPerPage": min(500, limit - seen),
            })
            hits = data.get("hits", [])
            if not hits:
                return
            for h in hits:
                cursor = min(cursor, int(h["created_at_i"]))
                if not h.get("title"):
                    continue
                seen += 1
                yield self._story(h)
                if seen >= limit:
                    return

    async def _complaints(self, limit: int, per_topic: int = 14, start: int | None = None) -> AsyncIterator[RawItem]:
        """Topic + cue searches. Topics rotate daily so small scheduled runs cover all of them over time."""
        start = date.today().toordinal() % len(TOPICS) if start is None else start
        ids: set[str] = set()
        total = 0
        for n in range(len(TOPICS)):
            words, stem = TOPICS[(start + n) % len(TOPICS)]
            got = 0
            for cue in CUES:
                if total >= limit:
                    return
                if got >= per_topic:
                    break
                data = await self.tools.get_json(f"{API}/search", {
                    "query": f"{words} {cue}", "tags": "comment", "hitsPerPage": 40,
                })
                for h in data.get("hits", []):
                    text = passage(h.get("comment_text") or "", stem)
                    if not text or h["objectID"] in ids:
                        continue
                    ids.add(h["objectID"])
                    got += 1
                    total += 1
                    yield RawItem(
                        source=self.name, external_id=str(h["objectID"]), kind="complaint",
                        url=ITEM.format(h["objectID"]), title=f"{words}: {text[:90]}", text=text,
                        published_at=from_unix(h.get("created_at_i")),
                        metadata={"topic": words, "story_title": h.get("story_title"), "story_id": h.get("story_id")},
                    )
                    if got >= per_topic or total >= limit:
                        break

    async def _search(self, query: str, limit: int) -> AsyncIterator[RawItem]:
        data = await self.tools.get_json(f"{API}/search", {
            "query": query, "tags": "(story,comment)", "hitsPerPage": min(limit, 100),
        })
        for h in data.get("hits", [])[:limit]:
            if h.get("comment_text"):
                yield RawItem(source=self.name, external_id=str(h["objectID"]), kind="complaint",
                              url=ITEM.format(h["objectID"]), title=h.get("story_title") or query,
                              text=h["comment_text"], published_at=from_unix(h.get("created_at_i")),
                              metadata={"query": query})
            elif h.get("title"):
                yield self._story(h)

    def _story(self, h: dict) -> RawItem:
        tags = h.get("_tags") or []
        return RawItem(
            source=self.name, external_id=str(h["objectID"]),
            kind="product" if ("show_hn" in tags or "Launch HN" in h["title"]) else "discussion",
            url=ITEM.format(h["objectID"]), title=h["title"], text=h.get("story_text") or "",
            published_at=from_unix(h.get("created_at_i")),
            metadata={"points": h.get("points"), "num_comments": h.get("num_comments"),
                      "product_url": h.get("url")},
        )


class HackerNewsComplaints(HackerNewsSource):
    """Only the topic-specific complaints (used to refresh demand evidence)."""

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        async for it in self._complaints(limit, start=0):
            yield it
