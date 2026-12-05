import asyncio

from src.sources.github import GitHubSource
from src.sources.hn import API as HN
from src.sources.hn import HackerNewsSource
from src.sources.yc import API as YC
from src.sources.yc import YCSource

from .conftest import FakeTools


def collect(src, limit, query=None):
    async def go():
        return [it async for it in src.items(limit=limit, query=query)]

    return asyncio.run(go())


def hn_story(i, ts):
    return {"objectID": str(i), "title": f"Show HN: Tool {i}", "created_at_i": ts, "points": 10,
            "story_text": "", "url": f"https://tool{i}.dev", "_tags": ["story", "show_hn"]}


def test_hn_walks_show_hn_backwards_and_collects_complaints():
    page1 = {"hits": [hn_story(1, 300), hn_story(2, 200)]}
    page2 = {"hits": [hn_story(3, 100)]}
    complaint = {"hits": [
        {"objectID": "c1", "comment_text": "I wish it would rain. Nothing about software here at all, sorry.",
         "created_at_i": 50},
        {"objectID": "c2", "comment_text": "Invoicing is my worst chore. I wish there was a tool that chased unpaid "
                                           "invoices for me.", "story_title": "Ask HN", "created_at_i": 60},
    ]}
    tools = FakeTools({f"{HN}/search_by_date": [page1, page2, {"hits": []}], f"{HN}/search": [complaint]})
    items = collect(HackerNewsSource(tools), limit=5)
    products = [i for i in items if i.kind == "product"]
    complaints = [i for i in items if i.kind == "complaint"]
    assert [p.external_id for p in products] == ["1", "2", "3"]
    assert "created_at_i<200" in tools.calls[1][1]["numericFilters"]  # cursor moved back in time
    assert products[0].url == "https://news.ycombinator.com/item?id=1"
    assert products[0].metadata["product_url"] == "https://tool1.dev"
    assert [c.external_id for c in complaints] == ["c2"]  # off-topic comment is not evidence
    assert complaints[0].metadata["topic"] and complaints[0].metadata["story_title"] == "Ask HN"


def test_passage_needs_cue_topic_and_software_together():
    from src.sources.passage import passage

    good = "I run a small studio. Sending invoices is painful and I wish there was an app for it. Bye."
    assert "invoices is painful" in passage(good, "invoic")
    far = "Invoices are fine. The weather is nice. We had lunch. I wish there was a better app for maps."
    assert passage(far, "invoic") == ""  # the topic is not near the complaint
    assert passage("I wish invoices would simply vanish from my whole life forever.", "invoic") == ""  # no software


def test_github_repos_without_description_are_skipped():
    repos = {"items": [
        {"id": 1, "name": "a", "description": None, "html_url": "u1"},
        {"id": 2, "name": "quizgen", "description": "Generate quizzes from PDFs", "html_url": "https://github.com/x/quizgen",
         "created_at": "2025-01-02T00:00:00Z", "topics": ["education"], "stargazers_count": 120},
    ]}
    tools = FakeTools({"https://api.github.com/search/repositories": [repos, {"items": []}]})
    items = collect(GitHubSource(tools), limit=1, query="quiz")
    assert len(items) == 1
    assert items[0].external_id == "repo:2" and items[0].metadata["topics"] == ["education"]
    assert items[0].published_at.year == 2025


def test_yc_newest_batches_first_and_stage_mapping():
    meta = {"batches": {"winter-2023": {}, "summer-2025": {}, "fall-2024": {}}}
    company = {"id": 7, "slug": "acme", "name": "Acme", "one_liner": "Payroll for clinics",
               "long_description": "Clinics lose hours on payroll.", "status": "Acquired", "launched_at": 1700000000,
               "industry": "Healthcare", "tags": ["payroll"], "url": "https://www.ycombinator.com/companies/acme"}
    tools = FakeTools({f"{YC}/meta.json": [meta], f"{YC}/batches/summer-2025.json": [[company]]})
    items = collect(YCSource(tools), limit=1)
    assert tools.calls[1][0].endswith("summer-2025.json")
    assert items[0].metadata["stage"] == "acquired"
    assert "Clinics lose hours" in items[0].text
