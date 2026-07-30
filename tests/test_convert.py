from tests.conftest import AUTH


def test_convert_json_retorna_pdf(client):
    resp = client.post("/convert", json={"html": "<h1>Olá</h1>"}, headers=AUTH)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/pdf"
    assert resp.content[:5] == b"%PDF-"
    assert resp.headers["x-cache"] == "MISS"


def test_convert_repetido_vem_do_cache(client):
    client.post("/convert", json={"html": "<h1>cache</h1>"}, headers=AUTH)
    resp = client.post("/convert", json={"html": "<h1>cache</h1>"}, headers=AUTH)
    assert resp.status_code == 200
    assert resp.headers["x-cache"] == "HIT"
    assert resp.content[:5] == b"%PDF-"


def test_convert_upload_de_arquivo(client):
    resp = client.post(
        "/convert",
        files={"file": ("pagina.html", b"<h1>arquivo</h1>", "text/html")},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert resp.content[:5] == b"%PDF-"


def test_convert_sem_api_key_401(client):
    resp = client.post("/convert", json={"html": "<h1>x</h1>"})
    assert resp.status_code == 401


def test_convert_key_errada_401(client):
    resp = client.post(
        "/convert", json={"html": "<h1>x</h1>"}, headers={"X-API-Key": "errada"}
    )
    assert resp.status_code == 401


def test_convert_sem_html_422(client):
    resp = client.post("/convert", json={"outra_coisa": 1}, headers=AUTH)
    assert resp.status_code == 422


def test_convert_html_grande_demais_413(client):
    grande = "<p>" + "x" * 5000 + "</p>"  # limite de teste é 2048 bytes
    resp = client.post("/convert", json={"html": grande}, headers=AUTH)
    assert resp.status_code == 413


def test_health_sem_auth(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
