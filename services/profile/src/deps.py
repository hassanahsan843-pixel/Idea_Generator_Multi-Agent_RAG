from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session

from .db import session_scope


def get_db(request: Request) -> Iterator[Session]:
    yield from session_scope(request.app.state.session_factory)


def get_redis(request: Request):
    return request.app.state.redis
