"""Product Hunt API v2 (GraphQL). Needs PRODUCTHUNT_TOKEN (M5 adds it)."""

from collections.abc import AsyncIterator

from ..models import RawItem
from .base import Source, from_iso

API = "https://api.producthunt.com/v2/api/graphql"
QUERY = """
query($after: String) {
  posts(order: VOTES, first: 20, after: $after) {
    pageInfo { endCursor hasNextPage }
    edges { node { id name tagline description url votesCount createdAt
                   topics(first: 5) { edges { node { name } } } } }
  }
}"""


class ProductHuntSource(Source):
    name = "producthunt"

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        after = None
        got = 0
        while got < limit:
            data = await self.tools.post_json(API, {"query": QUERY, "variables": {"after": after}})
            posts = ((data or {}).get("data") or {}).get("posts") or {}
            for e in posts.get("edges", []):
                n = e["node"]
                got += 1
                yield RawItem(
                    source=self.name, external_id=str(n["id"]), kind="product", url=n["url"], title=n["name"],
                    text=f"{n.get('tagline', '')}\n{n.get('description') or ''}".strip(),
                    published_at=from_iso(n.get("createdAt")),
                    metadata={"votes": n.get("votesCount"),
                              "topics": [t["node"]["name"] for t in n.get("topics", {}).get("edges", [])]},
                )
                if got >= limit:
                    return
            info = posts.get("pageInfo") or {}
            if not info.get("hasNextPage"):
                return
            after = info.get("endCursor")
