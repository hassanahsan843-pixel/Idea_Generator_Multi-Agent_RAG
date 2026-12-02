"""M2 Profile, Session and Cache. Routes call services, services call repositories (as in Assignment 1)."""

import os

import redis as redis_lib
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from common.health import health_router

from .db import make_engine, make_session_factory
from .routes import cache, ideas, runs, users


def create_app(engine=None, redis_client=None) -> FastAPI:
    app = FastAPI(title="M2 Profile, Session and Cache", version="1.0.0")
    engine = engine or make_engine()
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.redis = redis_client or redis_lib.Redis.from_url(
        os.getenv("REDIS_URL", "redis://redis:6379/0"), decode_responses=True
    )

    def check_db():
        with engine.connect() as c:
            c.execute(text("select 1"))

    app.include_router(health_router({"postgres": check_db, "redis": lambda: app.state.redis.ping()}))
    for r in (users.router, ideas.router, runs.router, cache.router):
        app.include_router(r)

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


def build():  # uvicorn --factory src.main:build
    return create_app()
