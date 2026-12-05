"""Minimal Qdrant REST client (httpx). REST instead of qdrant-client: no gRPC dependency, smaller images.

Collections:
  chunks  - one point per chunk: named dense vector "dense" + sparse vector "bm25" (IDF), used for hybrid search
  cards   - one point per card: dense vector "dense", used by M7 clustering and near-duplicate checks
"""

import uuid
from typing import Any

import httpx

DENSE_DIM = 384
CHUNKS = "chunks"
CARDS = "cards"


def point_id(key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


class Qdrant:
    def __init__(self, url: str, client: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.c = client or httpx.Client(timeout=60)

    def _req(self, method: str, path: str, **kw) -> Any:
        r = self.c.request(method, f"{self.url}{path}", **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"qdrant {method} {path}: {r.status_code} {r.text[:300]}")
        return r.json().get("result")

    def ready(self) -> bool:
        return self.c.get(f"{self.url}/readyz").status_code == 200

    def exists(self, name: str) -> bool:
        return bool(self._req("GET", f"/collections/{name}/exists")["exists"])

    def ensure_collections(self) -> None:
        if not self.exists(CHUNKS):
            self._req("PUT", f"/collections/{CHUNKS}", json={
                "vectors": {"dense": {"size": DENSE_DIM, "distance": "Cosine"}},
                "sparse_vectors": {"bm25": {"modifier": "idf"}},
            })
            for field, schema in [("source", "keyword"), ("niche_tags", "keyword"), ("kind", "keyword"),
                                  ("card_id", "keyword"), ("published_ts", "integer")]:
                self._req("PUT", f"/collections/{CHUNKS}/index", json={"field_name": field, "field_schema": schema})
        if not self.exists(CARDS):
            self._req("PUT", f"/collections/{CARDS}", json={
                "vectors": {"dense": {"size": DENSE_DIM, "distance": "Cosine"}},
            })
            for field, schema in [("source", "keyword"), ("kind", "keyword")]:
                self._req("PUT", f"/collections/{CARDS}/index", json={"field_name": field, "field_schema": schema})

    def upsert(self, collection: str, points: list[dict]) -> None:
        for i in range(0, len(points), 128):
            self._req("PUT", f"/collections/{collection}/points", params={"wait": "true"},
                      json={"points": points[i:i + 128]})

    def query(self, collection: str, body: dict) -> list[dict]:
        return self._req("POST", f"/collections/{collection}/points/query", json=body)["points"]

    def query_batch(self, collection: str, searches: list[dict]) -> list[list[dict]]:
        if not searches:
            return []
        res = self._req("POST", f"/collections/{collection}/points/query/batch", json={"searches": searches})
        return [r["points"] for r in res]

    def retrieve(self, collection: str, ids: list[str], with_vectors: bool = False) -> list[dict]:
        return self._req("POST", f"/collections/{collection}/points",
                         json={"ids": ids, "with_payload": True, "with_vector": with_vectors})

    def scroll(self, collection: str, with_vectors: bool = False, flt: dict | None = None, batch: int = 512):
        offset = None
        while True:
            body: dict = {"limit": batch, "with_payload": True, "with_vector": with_vectors}
            if offset is not None:
                body["offset"] = offset
            if flt:
                body["filter"] = flt
            res = self._req("POST", f"/collections/{collection}/points/scroll", json=body)
            yield from res["points"]
            offset = res.get("next_page_offset")
            if offset is None:
                return

    def count(self, collection: str) -> int:
        return int(self._req("POST", f"/collections/{collection}/points/count", json={"exact": True})["count"])

    def delete_cards(self, card_ids: list[str]) -> None:
        for name in (CHUNKS, CARDS):
            self._req("POST", f"/collections/{name}/points/delete", params={"wait": "true"},
                      json={"filter": {"must": [{"key": "card_id", "match": {"any": card_ids}}]}})

    def set_payload(self, collection: str, payload: dict, card_ids: list[str]) -> None:
        self._req("POST", f"/collections/{collection}/points/payload", params={"wait": "true"}, json={
            "payload": payload, "filter": {"must": [{"key": "card_id", "match": {"any": card_ids}}]},
        })
