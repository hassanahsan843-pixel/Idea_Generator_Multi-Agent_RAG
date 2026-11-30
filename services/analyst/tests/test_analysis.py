from datetime import UTC, datetime

import numpy as np

from src.analysis import Card, build_niches, find_gaps, is_need, keywords, source_weighted_trend, trend_stats

RNG = np.random.default_rng(0)


def vec(center: int, noise: float = 0.05) -> np.ndarray:
    v = np.zeros(16)
    v[center] = 1.0
    return v + RNG.normal(0, noise, 16)


def card(i, center, kind="product", source="yc", name="", summary="", month=1, year=2025):
    return Card(id=f"card_{i}", name=name or f"p{i}", summary=summary or f"product {i}", kind=kind, source=source,
                niche_tags=["fintech" if center == 0 else "health"], published=datetime(year, month, 1, tzinfo=UTC),
                vec=vec(center))


def test_trend_stats_detects_growth():
    rising = {f"2025-{m:02d}": 0.01 * m for m in range(1, 13)}
    slope, growth = trend_stats(rising)
    assert slope > 0 and growth > 0.5
    flat = {f"2025-{m:02d}": 0.1 for m in range(1, 13)}
    assert trend_stats(flat) == (0.0, 0.0)
    assert trend_stats({"2025-01": 0.1}) == (0.0, 0.0)  # too short


def test_trend_is_computed_within_each_source():
    """A niche whose cards all come from a source that was only sampled recently must not look 'rising'
    just because that source's volume grew."""
    members = [card(i, 0, source="hackernews", month=m) for i, m in enumerate([1, 2, 3, 4, 5, 6] * 2)]
    totals = {("hackernews", f"2025-{m:02d}"): 20 * m for m in range(1, 7)}  # volume grows, share falls
    _, growth = source_weighted_trend(members, totals)
    assert growth < 0


def test_niches_cluster_products_and_attach_complaints():
    cards = [card(i, 0, name=f"invoice tool {i}", summary="invoices payments billing") for i in range(30)]
    cards += [card(100 + i, 5, name=f"clinic app {i}", summary="clinic patients doctors") for i in range(30)]
    cards += [card(200, 5, kind="complaint", source="hackernews", summary="I wish there was an app for clinics")]
    ns = build_niches(cards, k=2)
    assert len(ns) == 2
    clinic = next(n for n in ns if "card_100" in n.card_ids)
    assert "card_200" in clinic.card_ids and clinic.n_complaints == 1
    assert clinic.name.startswith("health")
    assert all(n.id.startswith("niche_") for n in ns)


def test_is_need_requires_need_phrase_and_product_noun_and_skips_github():
    def c(summary, source="hackernews"):
        return Card("x", "t", summary, "complaint", source, [], None, np.zeros(2))

    assert is_need(c("I would pay for an app that tracks my medication"))
    assert not is_need(c("I wish there was more snow this year"))  # no product noun
    assert not is_need(c("Seriously."))
    assert not is_need(c("Please add a dark mode to the app", source="github"))


def test_gaps_come_from_needs_far_from_any_product():
    cards = [card(i, 0, summary="invoice billing tool") for i in range(20)]
    near = [card(300 + i, 0, kind="complaint", source="hackernews",
                 summary="I would pay for an invoice tool with billing") for i in range(4)]
    far = [card(400 + i, 9, kind="complaint", source="hackernews",
                summary="I wish there was an app to plan beekeeping hives") for i in range(4)]
    for f in far:
        f.vec = vec(9) * 0.3 + vec(0) * 0.7  # same niche, but weaker match to products
    ns = build_niches(cards + near + far, k=1)
    gaps = find_gaps(cards + near + far, ns, {c.id: c.id + "#c0" for c in cards + near + far})
    assert len(gaps) == 1
    assert all(e.startswith("card_4") for e in gaps[0].evidence_ids[:2])
    assert gaps[0].closest_products and gaps[0].closest_products[0]["card_id"].startswith("card_")


def test_keywords_are_distinctive_per_cluster():
    kw = keywords(["invoice billing invoice payments", "clinic patients clinic doctors",
                   "music songs playlist music", "invoice clinic music shared"], top=2)
    assert "invoice" in kw[0][0] and "clinic" in kw[1][0]
