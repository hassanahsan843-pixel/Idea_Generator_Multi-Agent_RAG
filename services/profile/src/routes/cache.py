from fastapi import APIRouter, Depends, HTTPException

from ..deps import get_redis
from ..schemas import CacheKeyIn, CachePut
from ..services.cache import CacheService, make_key

router = APIRouter(prefix="/cache")


@router.post("/key")
def key(body: CacheKeyIn):
    return {"key": make_key(body)}


@router.get("/{namespace}/{key}")
def get(namespace: str, key: str, redis=Depends(get_redis)):
    if namespace not in ("verdict", "retrieval"):
        raise HTTPException(404, "unknown namespace")
    hit = CacheService(redis).get(namespace, key)
    if hit is None:
        raise HTTPException(404, "miss")
    return {"cache_hit": True, "value": hit}


@router.put("")
def put(body: CachePut, redis=Depends(get_redis)):
    CacheService(redis).put(body.namespace, body.key, body.value, body.ttl_s)
    return {"saved": True}
