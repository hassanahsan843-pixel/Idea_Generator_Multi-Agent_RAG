"""Verdict and retrieval cache in Redis. The key holds every version that can change an answer (Guide section 12)."""

import hashlib
import json

from prometheus_client import Counter

from ..schemas import CacheKeyIn

HITS = Counter("cache_hits_total", "Cache hits", ["namespace"])
MISSES = Counter("cache_misses_total", "Cache misses", ["namespace"])
DEFAULT_TTL = {"verdict": 24 * 3600, "retrieval": 3600}


def make_key(k: CacheKeyIn) -> str:
    """hash(idea_text, profile_version, rubric_version, weights_version) + thresholds and engine versions.

    Any rule change (a new rubric, new weights, new thresholds, a new engine) gives a new key, so an old
    verdict cannot survive it.
    """
    norm = " ".join(k.idea_text.lower().split())
    raw = json.dumps(
        [norm, k.profile_version, k.rubric_version, k.weights_version, k.thresholds_version, k.engine_version]
    )
    return hashlib.sha256(raw.encode()).hexdigest()


class CacheService:
    def __init__(self, redis):
        self.r = redis

    def get(self, namespace: str, key: str) -> dict | None:
        raw = self.r.get(f"{namespace}:{key}")
        if raw is None:
            MISSES.labels(namespace).inc()
            return None
        HITS.labels(namespace).inc()
        return json.loads(raw)

    def put(self, namespace: str, key: str, value: dict, ttl_s: int | None) -> None:
        self.r.set(f"{namespace}:{key}", json.dumps(value), ex=ttl_s or DEFAULT_TTL[namespace])
