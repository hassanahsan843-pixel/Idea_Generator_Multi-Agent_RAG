from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, insert

from kbcore.db import card_sources, cards, chunks, metadata
from src.repo import KBRepo

NOW = datetime(2026, 11, 1, tzinfo=UTC)


@pytest.fixture
def repo(tmp_path):
    e = create_engine(f"sqlite:///{tmp_path / 'kb.db'}")
    metadata.create_all(e)
    base = {"summary": "", "problem": "", "customer": "unknown", "niche_tags": ["fintech"], "stage": "launched",
            "text": "", "metadata": {}, "published_at": NOW, "fetched_at": NOW}
    with e.begin() as c:
        c.execute(insert(cards), [
            {**base, "id": "card_a", "name": "A", "source": "hackernews", "url": "u_a", "norm_name": "a",
             "kind": "product"},
            {**base, "id": "card_b", "name": "B", "source": "yc", "url": "u_b", "norm_name": "b", "kind": "complaint"},
        ])
        c.execute(insert(chunks), [{"chunk_id": "card_a#c0", "card_id": "card_a", "idx": 0, "text": "alpha"},
                                   {"chunk_id": "card_b#c0", "card_id": "card_b", "idx": 0, "text": "beta"}])
        c.execute(insert(card_sources), [
            {"card_id": "card_a", "platform": "hackernews", "url": "u_a", "fetched_at": NOW},
            {"card_id": "card_a", "platform": "github", "url": "u_a2", "fetched_at": NOW},
            {"card_id": "card_b", "platform": "yc", "url": "u_b", "fetched_at": NOW},
        ])
    return KBRepo(e)


def test_evidence_stats_counts_independent_sources_and_platforms(repo):
    st = repo.evidence_stats(["card_a#c0", "card_b#c0", "card_zzz#c0"])
    assert (st.n_cards, st.n_sources, st.n_platforms) == (2, 3, 3)
    assert st.platforms == ["github", "hackernews", "yc"]
    assert (st.n_products, st.n_complaints) == (1, 1)
    assert st.missing_ids == ["card_zzz#c0"]


def test_evidence_lookup_includes_all_platforms(repo):
    ev = repo.evidence(["card_a#c0"])[0]
    assert ev["platforms"] == ["github", "hackernews"] and ev["quote"] == "alpha"


def test_card_and_coverage(repo):
    c = repo.card("card_a")
    assert c["evidence_ids"] == ["card_a#c0"] and len(c["sources"]) == 2
    cov = repo.coverage()
    assert cov["cards"] == 2 and cov["multi_platform_cards"] == 1
    assert repo.card("nope") is None
