import pytest

from app.renderer import ExternalAssetBlocked, _make_url_fetcher, render_pdf

# PNG 1x1 transparente, para testar data: URIs
PNG_DATA_URI = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk"
    "YPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)


def test_render_pdf_retorna_bytes_de_pdf():
    pdf = render_pdf("<h1>Olá mundo</h1>")
    assert pdf[:5] == b"%PDF-"


def test_render_com_imagem_data_uri():
    pdf = render_pdf(f'<img src="{PNG_DATA_URI}">')
    assert pdf[:5] == b"%PDF-"


def test_render_com_img_externa_bloqueada_nao_quebra():
    # WeasyPrint loga aviso e segue sem a imagem — o PDF sai mesmo assim
    pdf = render_pdf('<img src="http://example.com/x.png">')
    assert pdf[:5] == b"%PDF-"


def test_fetcher_default_bloqueia_http():
    fetcher = _make_url_fetcher(allow_external=False)
    with pytest.raises(ExternalAssetBlocked):
        fetcher("http://example.com/style.css")


def test_fetcher_default_permite_data_uri():
    fetcher = _make_url_fetcher(allow_external=False)
    result = fetcher(PNG_DATA_URI)
    assert result.headers.get_content_type() == "image/png"


# --- Invariantes da política com allow_external=True ---
# Mesmo com externos liberados, estes destinos NUNCA podem passar.


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/interno.png",
        "http://169.254.169.254/latest/meta-data/",  # metadata de cloud
        "http://192.168.1.1/roteador.css",
        "http://10.0.0.5/privado.png",
    ],
)
def test_ips_privados_bloqueados_mesmo_com_externo_liberado(url):
    fetcher = _make_url_fetcher(allow_external=True)
    with pytest.raises(ExternalAssetBlocked):
        fetcher(url)


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/arquivo.css",
    ],
)
def test_esquemas_nao_http_bloqueados_mesmo_com_externo_liberado(url):
    fetcher = _make_url_fetcher(allow_external=True)
    with pytest.raises(ExternalAssetBlocked):
        fetcher(url)


def test_host_publico_permitido_quando_liberado(monkeypatch):
    import app.renderer as renderer_mod

    # Evita rede no teste: resolve "cdn.exemplo.com" para um IP público fake
    monkeypatch.setattr(
        renderer_mod, "_resolve_host", lambda host: ["93.184.216.34"]
    )
    assert renderer_mod._external_url_allowed("https://cdn.exemplo.com/logo.png")
