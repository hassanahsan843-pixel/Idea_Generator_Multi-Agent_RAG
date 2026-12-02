import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from src.main import create_app
from src.models import Base


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    app = create_app(engine=engine, redis_client=fakeredis.FakeRedis(decode_responses=True))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user(client):
    r = client.post("/users", json={"email": "ali@example.com", "password": "correct horse"})
    assert r.status_code == 201
    return r.json()
