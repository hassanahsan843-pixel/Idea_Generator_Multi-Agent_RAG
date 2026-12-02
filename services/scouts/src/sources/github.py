"""GitHub REST API: public repositories (products) and feature-request issues (complaints)."""

from collections.abc import AsyncIterator

from ..models import RawItem
from .base import Source, from_iso

API = "https://api.github.com"

REPO_QUERIES = [
    "topic:saas stars:>30",
    "topic:productivity stars:>50",
    "topic:education stars:>30",
    "topic:developer-tools stars:>50",
    "topic:self-hosted stars:>100",
    "topic:fintech stars:>30",
    "topic:healthcare stars:>20",
    "topic:ecommerce stars:>30",
    "topic:llm-app stars:>50",
    "topic:no-code stars:>30",
    "topic:analytics stars:>50",
    "topic:chrome-extension stars:>50",
]
ISSUE_QUERY = 'is:issue label:"feature request" comments:>8'


class GitHubSource(Source):
    name = "github"

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        if query:
            async for it in self._repos(f"{query} stars:>10", limit):
                yield it
            return
        issues = limit // 6
        per_query = max(1, (limit - issues) // len(REPO_QUERIES))
        for q in REPO_QUERIES:
            async for it in self._repos(q, per_query):
                yield it
        async for it in self._issues(issues):
            yield it

    async def _repos(self, q: str, limit: int) -> AsyncIterator[RawItem]:
        page, got = 1, 0
        while got < limit and page <= 10:  # search API returns at most 1000 results
            data = await self.tools.get_json(f"{API}/search/repositories", {
                "q": q, "sort": "stars", "order": "desc", "per_page": min(100, limit), "page": page,
            })
            items = data.get("items", [])
            if not items:
                return
            for r in items:
                if not r.get("description"):
                    continue
                got += 1
                yield RawItem(
                    source=self.name, external_id=f"repo:{r['id']}", kind="product", url=r["html_url"],
                    title=r["name"], text=r["description"], published_at=from_iso(r.get("created_at")),
                    metadata={"stars": r.get("stargazers_count"), "topics": r.get("topics", []),
                              "language": r.get("language"), "homepage": r.get("homepage"),
                              "full_name": r.get("full_name"), "query": q},
                )
                if got >= limit:
                    return
            page += 1

    async def _issues(self, limit: int) -> AsyncIterator[RawItem]:
        page, got = 1, 0
        while got < limit and page <= 10:
            data = await self.tools.get_json(f"{API}/search/issues", {
                "q": ISSUE_QUERY, "sort": "comments", "order": "desc", "per_page": min(100, limit), "page": page,
            })
            items = data.get("items", [])
            if not items:
                return
            for i in items:
                got += 1
                repo = i.get("repository_url", "").removeprefix(f"{API}/repos/")
                yield RawItem(
                    source=self.name, external_id=f"issue:{i['id']}", kind="complaint", url=i["html_url"],
                    title=i["title"], text=(i.get("body") or "")[:4000],
                    published_at=from_iso(i.get("created_at")),
                    metadata={"repo": repo, "comments": i.get("comments"),
                              "reactions": (i.get("reactions") or {}).get("total_count")},
                )
                if got >= limit:
                    return
            page += 1
