"""Y Combinator company directory via the open yc-oss dataset (https://github.com/yc-oss/api, MIT).

It is a static JSON export of the public YC directory, published on GitHub Pages, so robots.txt applies
(M5 checks it). One request per batch keeps responses small.
"""

from collections.abc import AsyncIterator

from ..models import RawItem
from .base import Source, from_unix

API = "https://yc-oss.github.io/api"

STATUS_TO_STAGE = {"Active": "launched", "Acquired": "acquired", "Public": "public", "Inactive": "inactive"}


class YCSource(Source):
    name = "yc"

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        batches = await self.tools.get_json(f"{API}/meta.json")
        names = self._batch_slugs(batches)
        got = 0
        for slug in names:
            companies = await self.tools.get_json(f"{API}/batches/{slug}.json")
            for c in companies or []:
                if query and query.lower() not in f"{c.get('one_liner', '')} {c.get('long_description', '')}".lower():
                    continue
                if not c.get("one_liner"):
                    continue
                got += 1
                yield self._item(c)
                if got >= limit:
                    return

    @staticmethod
    def _batch_slugs(meta: dict) -> list[str]:
        """Newest batches first. meta.json lists batches as {name: {count, url}} or a list."""
        batches = meta.get("batches", {})
        slugs = list(batches.keys()) if isinstance(batches, dict) else [b.get("slug", b) for b in batches]

        def order(s: str):
            season = {"winter": 0, "spring": 1, "summer": 2, "fall": 3, "x": 4}
            parts = s.split("-")
            year = int(parts[-1]) if parts[-1].isdigit() else 0
            return (year, season.get(parts[0], 0))

        return sorted(slugs, key=order, reverse=True)

    def _item(self, c: dict) -> RawItem:
        return RawItem(
            source=self.name, external_id=str(c.get("id") or c["slug"]), kind="product",
            url=c.get("url") or f"https://www.ycombinator.com/companies/{c['slug']}",
            title=c["name"], text=f"{c.get('one_liner', '')}\n{c.get('long_description') or ''}".strip(),
            published_at=from_unix(c.get("launched_at")),
            metadata={
                "one_liner": c.get("one_liner"), "industry": c.get("industry"),
                "subindustry": c.get("subindustry"), "tags": c.get("tags", []), "batch": c.get("batch"),
                "stage": STATUS_TO_STAGE.get(c.get("status", ""), "unknown"), "team_size": c.get("team_size"),
                "website": c.get("website"),
            },
        )
