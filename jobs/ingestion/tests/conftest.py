import hashlib
from datetime import UTC, datetime

import numpy as np
import pytest
from sqlalchemy import create_engine, insert

from kbcore.db import metadata, raw_items
from src.pipeline import Embedder, Ingestor


def fake_dense(texts):
    """Deterministic bag-of-words vectors, so identical texts are identical and similar texts are close."""
    out = []
    for t in texts:
        v = np.zeros(384, dtype=np.float32)
        for w in t.lower().split():
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 384] += 1
        n = np.linalg.norm(v) or 1.0
        out.append((v / n).tolist())
    return out


def fake_sparse(texts):
    return [{"indices": [1], "values": [1.0]} for _ in texts]


class FakeQdrant:
    def __init__(self):
        self.cols: dict[str, dict[str, dict]] = {"chunks": {}, "cards": {}}

    def ensure_collections(self):
        pass

    def upsert(self, col, points):
        for p in points:
            self.cols[col][p["id"]] = {**p}

    def retrieve(self, col, ids, with_vectors=False):
        return [{"id": i, "payload": self.cols[col][i]["payload"], "vector": self.cols[col][i]["vector"]}
                for i in ids if i in self.cols[col]]

    def query_batch(self, col, searches):
        res = []
        for s in searches:
            q = np.asarray(s["query"])
            src = s["filter"]["must"][0]["match"]["value"]
            hits = [{"score": float(q @ np.asarray(p["vector"]["dense"])), "payload": p["payload"]}
                    for p in self.cols[col].values() if p["payload"]["source"] == src]
            res.append(sorted(hits, key=lambda h: -h["score"])[:1])
        return res

    def set_payload(self, col, payload, card_ids):
        for p in self.cols[col].values():
            if p["payload"]["card_id"] in card_ids:
                p["payload"].update(payload)

    def scroll(self, col, with_vectors=False, flt=None, batch=512):
        yield from ({"id": k, "payload": p["payload"]} for k, p in list(self.cols[col].items()))

    def count(self, col):
        return len(self.cols[col])


@pytest.fixture
def engine(tmp_path):
    e = create_engine(f"sqlite:///{tmp_path / 'kb.db'}")
    metadata.create_all(e)
    return e


@pytest.fixture
def qdrant():
    return FakeQdrant()


@pytest.fixture
def ingestor(engine, qdrant):
    return Ingestor(engine, qdrant, Embedder(fake_dense, fake_sparse))


def add_raw(engine, items):
    now = datetime(2026, 11, 1, tzinfo=UTC)
    with engine.begin() as c:
        c.execute(insert(raw_items), [{"text": "", "metadata": {}, "published_at": now, "fetched_at": now,
                                       "processed": False, **it} for it in items])
