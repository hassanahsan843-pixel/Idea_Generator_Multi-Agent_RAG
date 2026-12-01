"""Embedding models (fastembed / ONNX, CPU). Downloaded at image build time into FASTEMBED_CACHE_PATH,
because pods have no internet egress at runtime (only M5 does)."""

import os
from functools import lru_cache

DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "  # bge query instruction


def _cache() -> str | None:
    return os.getenv("FASTEMBED_CACHE_PATH")


@lru_cache(maxsize=1)
def dense_model():
    from fastembed import TextEmbedding

    return TextEmbedding(DENSE_MODEL, cache_dir=_cache())


@lru_cache(maxsize=1)
def sparse_model():
    from fastembed import SparseTextEmbedding

    return SparseTextEmbedding(SPARSE_MODEL, cache_dir=_cache())


@lru_cache(maxsize=1)
def reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    return TextCrossEncoder(RERANK_MODEL, cache_dir=_cache())


def embed_dense(texts: list[str], batch_size: int = 16) -> list[list[float]]:
    # small batches keep the ONNX runtime working memory low (a pod was OOM-killed at batch 64)
    return [v.tolist() for v in dense_model().embed(texts, batch_size=batch_size)]


def embed_query(text: str) -> list[float]:
    return next(iter(dense_model().embed([QUERY_PREFIX + text]))).tolist()


def embed_sparse(texts: list[str]) -> list[dict]:
    embs = sparse_model().embed(texts, batch_size=16)
    return [{"indices": e.indices.tolist(), "values": e.values.tolist()} for e in embs]


def embed_sparse_query(text: str) -> dict:
    e = next(iter(sparse_model().query_embed(text)))
    return {"indices": e.indices.tolist(), "values": e.values.tolist()}


def rerank(query: str, docs: list[str]) -> list[float]:
    # batch 8: measured peak 669 MiB vs 2,181 MiB at the default 64 (eval Job was OOM-killed at 2 GiB)
    return [float(s) for s in reranker().rerank(query, docs, batch_size=8)]


def warm_up(with_reranker: bool = True) -> None:
    """Called during `docker build` to bake the models into the image."""
    embed_dense(["warm up"])
    embed_sparse(["warm up"])
    if with_reranker:
        rerank("warm up", ["warm up"])
