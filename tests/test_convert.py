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


def test_convert_com_margin(client):
    resp = client.post(
        "/convert", json={"html": "<h1>m</h1>", "margin": "12mm"}, headers=AUTH
    )
    assert resp.status_code == 200
    assert resp.content[:5] == b"%PDF-"


def test_margins_diferentes_nao_compartilham_cache(client):
    a = client.post("/convert", json={"html": "<h1>m</h1>"}, headers=AUTH)
    b = client.post(
        "/convert", json={"html": "<h1>m</h1>", "margin": "5mm"}, headers=AUTH
    )
    c = client.post(
        "/convert", json={"html": "<h1>m</h1>", "margin": "5mm"}, headers=AUTH
    )
    assert a.headers["x-cache"] == "MISS"
    assert b.headers["x-cache"] == "MISS"  # margem nova = render novo
    assert c.headers["x-cache"] == "HIT"


def test_convert_margin_invalida_422(client):
    resp = client.post(
        "/convert",
        json={"html": "<h1>m</h1>", "margin": "12mm } h1 { color: red"},
        headers=AUTH,
    )
    assert resp.status_code == 422


def test_convert_multipart_com_margin(client):
    resp = client.post(
        "/convert",
        files={"file": ("p.html", b"<h1>m</h1>", "text/html")},
        data={"margin": "8mm"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert resp.content[:5] == b"%PDF-"


def _n_paginas(pdf: bytes) -> int:
    from io import BytesIO

    from pypdf import PdfReader

    return len(PdfReader(BytesIO(pdf)).pages)


def test_convert_single_page_json(client):
    html = "<h1>t</h1>" + "<p>x</p>" * 100
    resp = client.post(
        "/convert", json={"html": html, "single_page": True}, headers=AUTH
    )
    assert resp.status_code == 200
    assert _n_paginas(resp.content) == 1


def test_convert_single_page_multipart(client):
    conteudo = ("<h1>t</h1>" + "<p>x</p>" * 100).encode()
    resp = client.post(
        "/convert",
        files={"file": ("p.html", conteudo, "text/html")},
        data={"single_page": "true"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert _n_paginas(resp.content) == 1


def test_convert_single_page_invalido_422(client):
    resp = client.post(
        "/convert", json={"html": "<h1>x</h1>", "single_page": "talvez"}, headers=AUTH
    )
    assert resp.status_code == 422


def test_convert_com_filename_no_json(client):
    resp = client.post(
        "/convert",
        json={"html": "<h1>x</h1>", "filename": "Evidencia_Controle25.pdf"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert (
        resp.headers["content-disposition"]
        == 'attachment; filename="Evidencia_Controle25.pdf"'
    )


def test_convert_com_filename_no_multipart(client):
    resp = client.post(
        "/convert",
        files={"file": ("p.html", b"<h1>x</h1>", "text/html")},
        data={"filename": "relatorio-final"},
        headers=AUTH,
    )
    assert resp.status_code == 200
    # .pdf é acrescentado se faltar
    assert (
        resp.headers["content-disposition"]
        == 'attachment; filename="relatorio-final.pdf"'
    )


def test_convert_sem_filename_nao_tem_header(client):
    resp = client.post("/convert", json={"html": "<h1>x</h1>"}, headers=AUTH)
    assert "content-disposition" not in resp.headers


def test_filename_sanitizado(client):
    # barras, aspas e quebras de linha são removidas; .pdf é acrescentado
    resp = client.post(
        "/convert",
        json={"html": "<h1>x</h1>", "filename": '../../etc/pas"swd\r\n'},
        headers=AUTH,
    )
    assert resp.status_code == 200
    assert (
        resp.headers["content-disposition"]
        == 'attachment; filename="....etcpasswd.pdf"'
    )
