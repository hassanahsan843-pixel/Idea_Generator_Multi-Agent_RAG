from sqlalchemy import func, select

from kbcore.db import card_sources, cards, chunks, ingestion_runs, raw_items

from .conftest import add_raw

ACME_HN = {"source": "hackernews", "external_id": "11", "kind": "product", "url": "https://news.ycombinator.com/item?id=11",
           "title": "Show HN: Acme Payroll – payroll software for dental clinics",
           "text": "Payroll software for dental clinics that handles shifts and tax."}
ACME_YC = {"source": "yc", "external_id": "22", "kind": "product", "url": "https://www.ycombinator.com/companies/acme",
           "title": "Acme Payroll", "text": "payroll software for dental clinics that handles shifts and tax",
           "metadata": {"one_liner": "payroll software for dental clinics"}}
OTHER = {"source": "github", "external_id": "repo:3", "kind": "product", "url": "https://github.com/x/y",
         "title": "y", "text": "A terminal music player written in Rust"}


def count(engine, table):
    with engine.connect() as c:
        return c.execute(select(func.count()).select_from(table)).scalar()


def test_ingest_creates_cards_chunks_and_vectors(engine, qdrant, ingestor):
    add_raw(engine, [ACME_HN, OTHER])
    st = ingestor.run()
    assert (st.processed, st.added) == (2, 2)
    assert count(engine, cards) == 2 and count(engine, chunks) == 2
    assert len(qdrant.cols["chunks"]) == 2 and len(qdrant.cols["cards"]) == 2
    payload = next(iter(qdrant.cols["chunks"].values()))["payload"]
    assert payload["chunk_id"].startswith(payload["card_id"] + "#c")
    with engine.connect() as c:
        assert c.execute(select(ingestion_runs.c.added)).scalar() == 2


def test_rerun_is_idempotent(engine, qdrant, ingestor):
    add_raw(engine, [ACME_HN, OTHER])
    ingestor.run()
    with engine.begin() as c:  # force a re-process of everything
        c.execute(raw_items.update().values(processed=False))
    st = ingestor.run()
    assert st.added == 0 and st.merged == 2
    assert count(engine, cards) == 2 and len(qdrant.cols["chunks"]) == 2


def test_same_product_on_two_platforms_is_merged_into_one_card(engine, qdrant, ingestor):
    add_raw(engine, [ACME_HN])
    ingestor.run()
    add_raw(engine, [ACME_YC])
    st = ingestor.run()
    assert st.merged == 1 and st.added == 0
    assert count(engine, cards) == 1 and count(engine, card_sources) == 2
    plats = {p["payload"]["platforms"].__str__() for p in qdrant.cols["chunks"].values()}
    assert plats == {"['hackernews', 'yc']"}


def test_near_identical_text_from_same_source_is_dropped(engine, ingestor):
    dup = {**OTHER, "external_id": "repo:4", "url": "https://github.com/z/y"}
    add_raw(engine, [OTHER, dup])
    st = ingestor.run()
    assert st.added == 1 and st.dropped == 1


def test_snapshot_round_trip(engine, qdrant, ingestor, tmp_path):
    from sqlalchemy import create_engine

    from kbcore.db import metadata
    from src.pipeline import Embedder, Ingestor

    from .conftest import FakeQdrant, fake_dense, fake_sparse

    add_raw(engine, [ACME_HN, OTHER])
    ingestor.run()
    snap = tmp_path / "cards.jsonl.gz"
    assert ingestor.export_snapshot(snap) == 2

    e2 = create_engine(f"sqlite:///{tmp_path / 'kb2.db'}")
    metadata.create_all(e2)
    q2 = FakeQdrant()
    st = Ingestor(e2, q2, Embedder(fake_dense, fake_sparse)).import_snapshot(snap)
    assert st.added == 2 and count(e2, cards) == 2 and len(q2.cols["chunks"]) == 2


def test_repair_reindexes_cards_without_vectors(engine, qdrant, ingestor):
    add_raw(engine, [ACME_HN, OTHER])
    ingestor.run()
    qdrant.cols["cards"].clear()  # simulate a crash that lost the vectors
    qdrant.cols["chunks"].clear()
    assert ingestor.repair() == 2
    assert len(qdrant.cols["cards"]) == 2 and len(qdrant.cols["chunks"]) == 2
    assert ingestor.repair() == 0


def test_vectors_are_written_before_rows(engine, qdrant, ingestor):
    """If indexing fails, no Postgres row exists, so the next run retries the item."""
    def boom(*_):
        raise RuntimeError("qdrant down")

    qdrant.upsert = boom
    add_raw(engine, [OTHER])
    import pytest

    with pytest.raises(RuntimeError):
        ingestor.run()
    assert count(engine, cards) == 0


GENERIC = {"source": "hackernews", "external_id": "77", "kind": "complaint", "url": "https://news.ycombinator.com/item?id=77",
           "title": "Method Contracts", "text": "I wish him well. The weather was bad all week."}
NEEDED = {"source": "hackernews", "external_id": "78", "kind": "complaint", "url": "https://news.ycombinator.com/item?id=78",
          "title": "invoicing", "text": "I wish there was a tool that chased unpaid invoices."}


def test_generic_complaints_are_not_ingested(engine, ingestor):
    add_raw(engine, [GENERIC, NEEDED])
    st = ingestor.run()
    assert (st.processed, st.added, st.dropped) == (2, 1, 1)
    assert ingestor.run().processed == 0  # the dropped item is not retried
