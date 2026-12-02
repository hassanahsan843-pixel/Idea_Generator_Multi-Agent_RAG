"""/health and /ready helpers every service shares."""

import inspect
from collections.abc import Awaitable, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse

Check = Callable[[], Awaitable[object] | object]


def health_router(checks: dict[str, Check] | None = None) -> APIRouter:  # noqa: D401
    """/health: process is alive. /ready: every dependency in `checks` answers (raises = not ready)."""
    router = APIRouter()

    @router.get("/health")
    def health():
        return {"status": "ok"}

    @router.get("/ready")
    async def ready():
        failed: dict[str, str] = {}
        for name, check in (checks or {}).items():
            try:
                out = check()
                if inspect.isawaitable(out):
                    await out
            except Exception as e:
                failed[name] = str(e)[:200]
        if failed:
            return JSONResponse(status_code=503, content={"status": "not ready", "failed": failed})
        return {"status": "ready"}

    return router
