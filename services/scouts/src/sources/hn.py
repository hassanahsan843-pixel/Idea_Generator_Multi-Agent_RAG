"""Hacker News through the official Algolia HN Search API (https://hn.algolia.com/api).

Products: "Show HN" and "Launch HN" stories. Complaints: comments that ask for something missing.
"""

import time
from collections.abc import AsyncIterator

from ..models import RawItem
from .base import Source, from_unix

API = "https://hn.algolia.com/api/v1"
ITEM = "https://news.ycombinator.com/item?id={}"

COMPLAINT_PHRASES = [
    '"I wish there was"',
    '"I would pay for"',
    '"is there a tool"',
    '"why is there no"',
    '"I\'d pay for"',
    '"wish someone would build"',
    '"there is no good"',
]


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

    async def _complaints(self, limit: int) -> AsyncIterator[RawItem]:
        per_phrase = max(1, limit // len(COMPLAINT_PHRASES) + 1)
        seen = 0
        ids: set[str] = set()  # different phrases can match the same comment
        for phrase in COMPLAINT_PHRASES:
            page = 0
            got = 0
            while got < per_phrase and seen < limit:
                data = await self.tools.get_json(f"{API}/search", {
                    "query": phrase, "tags": "comment", "hitsPerPage": 100, "page": page,
                })
                hits = data.get("hits", [])
                if not hits:
                    break
                for h in hits:
                    text = h.get("comment_text") or ""
                    if len(text) < 60 or h["objectID"] in ids:
                        continue
                    ids.add(h["objectID"])
                    got += 1
                    seen += 1
                    yield RawItem(
                        source=self.name, external_id=str(h["objectID"]), kind="complaint",
                        url=ITEM.format(h["objectID"]), title=h.get("story_title") or phrase.strip('"'),
                        text=text, published_at=from_unix(h.get("created_at_i")),
                        metadata={"points": h.get("points"), "story_id": h.get("story_id"), "phrase": phrase},
                    )
                    if got >= per_phrase or seen >= limit:
                        break
                page += 1
                if page >= data.get("nbPages", 0):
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
