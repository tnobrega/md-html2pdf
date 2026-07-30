import fakeredis
import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.config import Settings, get_settings
from app.main import app, get_redis
from tests.conftest import AUTH, TEST_KEY

CONTAINER_IP = "172.18.0.5"  # IP fake do container permitido na rede Docker


@pytest.fixture
def client_factory(monkeypatch):
    """Cria um client HTTP simulando um IP de origem específico."""

    def make(source_ip: str, allowed_client: str | None = "app-cliente:4567"):
        settings = Settings(api_keys=TEST_KEY, allowed_client=allowed_client)
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_redis] = lambda: fakeredis.FakeRedis()
        monkeypatch.setattr(main_mod, "_resolve_host", lambda host: [CONTAINER_IP])
        return TestClient(app, client=(source_ip, 42000))

    yield make
    app.dependency_overrides.clear()


def test_container_permitido_passa(client_factory):
    c = client_factory(CONTAINER_IP)
    resp = c.post("/convert", json={"html": "<h1>ok</h1>"}, headers=AUTH)
    assert resp.status_code == 200


def test_origem_desconhecida_403(client_factory):
    c = client_factory("172.18.0.99")
    resp = c.post("/convert", json={"html": "<h1>x</h1>"}, headers=AUTH)
    assert resp.status_code == 403


def test_loopback_sempre_permitido(client_factory):
    # healthcheck do próprio container vem de 127.0.0.1
    c = client_factory("127.0.0.1")
    assert c.get("/health").status_code == 200


def test_sem_restricao_aceita_qualquer_origem(client_factory):
    c = client_factory("10.9.9.9", allowed_client=None)
    resp = c.post("/convert", json={"html": "<h1>livre</h1>"}, headers=AUTH)
    assert resp.status_code == 200


def test_porta_na_variavel_e_ignorada(client_factory):
    # "app-cliente" sem porta funciona igual — só o nome é usado no match
    c = client_factory(CONTAINER_IP, allowed_client="app-cliente")
    resp = c.post("/convert", json={"html": "<h1>ok</h1>"}, headers=AUTH)
    assert resp.status_code == 200
