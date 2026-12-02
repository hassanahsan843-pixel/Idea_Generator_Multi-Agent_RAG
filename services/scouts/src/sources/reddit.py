"""Reddit official API (app-only OAuth; M5 adds the token). Needs REDDIT_CLIENT_ID/SECRET."""

from collections.abc import AsyncIterator

from ..models import RawItem
from .base import Source, from_unix

API = "https://oauth.reddit.com"
SUBREDDITS = ["SideProject", "startups", "SaaS", "Entrepreneur", "smallbusiness", "productivity"]
COMPLAINT_QUERY = '"I wish there was" OR "is there an app" OR "would pay for"'


class RedditSource(Source):
    name = "reddit"

    async def items(self, limit: int, query: str | None = None) -> AsyncIterator[RawItem]:
        per_sub = max(1, limit // len(SUBREDDITS))
        got = 0
        for sub in SUBREDDITS:
            after = None
            sub_got = 0
            while sub_got < per_sub:
                params = {"limit": 100, "t": "year", "raw_json": 1}
                if after:
                    params["after"] = after
                if query or sub_got >= per_sub // 2:
                    params.update({"q": query or COMPLAINT_QUERY, "restrict_sr": 1, "sort": "top"})
                    path = f"{API}/r/{sub}/search"
                else:
                    path = f"{API}/r/{sub}/top"
                data = await self.tools.get_json(path, params)
                children = (data.get("data") or {}).get("children", [])
                if not children:
                    break
                for ch in children:
                    p = ch.get("data", {})
                    if p.get("over_18") or p.get("removed_by_category"):
                        continue
                    sub_got += 1
                    got += 1
                    is_complaint = "search" in path
                    yield RawItem(
                        source=self.name, external_id=p["id"], kind="complaint" if is_complaint else "discussion",
                        url=f"https://www.reddit.com{p.get('permalink', '')}", title=p.get("title", ""),
                        text=(p.get("selftext") or "")[:4000], published_at=from_unix(p.get("created_utc")),
                        metadata={"subreddit": sub, "score": p.get("score"), "num_comments": p.get("num_comments")},
                    )
                    if sub_got >= per_sub or got >= limit:
                        break
                after = (data.get("data") or {}).get("after")
                if not after or got >= limit:
                    break
            if got >= limit:
                return
