import os

import fakeredis
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("API_KEYS", "test-key")

from app.config import Settings, get_settings
from app.main import app, get_redis

TEST_KEY = "test-key"
AUTH = {"X-API-Key": TEST_KEY}


def test_settings() -> Settings:
    return Settings(
        api_keys=f"{TEST_KEY},outra-key",
        max_html_bytes=2048,
        cache_ttl_seconds=60,
    )


@pytest.fixture
def redis_client():
    return fakeredis.FakeRedis()


@pytest.fixture
def client(redis_client):
    app.dependency_overrides[get_settings] = test_settings
    app.dependency_overrides[get_redis] = lambda: redis_client
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
