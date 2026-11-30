from datetime import date

from src.models import Filters, SearchRequest
from src.search import Searcher, qdrant_filter


class FakeEmbed:
    @staticmethod
    def embed_query(t):
        return [0.1] * 384

    @staticmethod
    def embed_sparse_query(t):
        return {"indices": [1], "values": [1.0]}

    @staticmethod
    def rerank(q, docs):
        # prefer docs mentioning "invoice"
        return [10.0 if "invoice" in d else 0.0 for d in docs]


def point(card, idx, text, score=0.5):
    return {"score": score, "payload": {
        "chunk_id": f"{card}#c{idx}", "card_id": card, "text": text, "name": card, "source": "hackernews",
        "url": f"https://x/{card}", "kind": "product", "niche_tags": ["fintech"], "platforms": ["hackernews"],
        "published_ts": 1735689600}}


class FakeQdrant:
    def __init__(self, points):
        self.points = points
        self.bodies = []

    def query(self, col, body):
        self.bodies.append(body)
        return [dict(p) for p in self.points]


def test_filter_translation():
    f = qdrant_filter(Filters(sources=["yc"], kinds=["complaint"], date_from=date(2025, 1, 1),
                              exclude_card_ids=["card_x"]))
    keys = [c["key"] for c in f["must"]]
    assert keys == ["source", "kind", "published_ts"]
    assert f["must"][2]["range"]["gte"] == 1735689600
    assert f["must_not"][0]["match"]["any"] == ["card_x"]
    assert qdrant_filter(Filters()) is None


def test_hybrid_body_uses_rrf_with_filter_in_each_prefetch():
    q = FakeQdrant([])
    Searcher(q, FakeEmbed).search(SearchRequest(query="invoices", mode="hybrid", filters=Filters(sources=["yc"])))
    body = q.bodies[0]
    assert body["query"] == {"fusion": "rrf"}
    assert [p["using"] for p in body["prefetch"]] == ["dense", "bm25"]
    assert all(p["filter"]["must"][0]["key"] == "source" for p in body["prefetch"])


def test_rerank_reorders_and_limits_chunks_per_card():
    q = FakeQdrant([point("card_a", 0, "a tool"), point("card_a", 1, "another a"), point("card_a", 2, "third a"),
                    point("card_b", 0, "invoice generator")])
    items = Searcher(q, FakeEmbed).search(SearchRequest(query="invoices", k=5, max_per_card=2))
    assert items[0].card_id == "card_b" and items[0].evidence_id == "card_b#c0"
    assert sum(1 for i in items if i.card_id == "card_a") == 2
    assert items[0].published_at == "2025-01-01"
